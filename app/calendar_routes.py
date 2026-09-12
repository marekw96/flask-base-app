"""
Calendar blueprint — UI views and JSON API endpoints.

UI Routes (calendar_bp):
  GET  /calendars                         – list all accessible calendars
  GET  /calendars/new                     – form to create a calendar
  POST /calendars/new                     – create a calendar
  GET  /calendars/<id>                    – calendar view (day/week/month)
  GET  /calendars/<id>/edit              – edit calendar metadata
  POST /calendars/<id>/edit              – save calendar metadata
  POST /calendars/<id>/delete            – delete calendar
  POST /calendars/<id>/share             – share calendar with another user
  POST /calendars/<id>/unshare/<uid>     – revoke a user's share
  GET  /calendars/<id>/events/new        – form to create an event
  POST /calendars/<id>/events/new        – create an event
  GET  /calendars/<id>/events/<eid>      – event detail view
  GET  /calendars/<id>/events/<eid>/edit – edit event form
  POST /calendars/<id>/events/<eid>/edit – save event edits
  POST /calendars/<id>/events/<eid>/delete – delete event

API Routes (api_calendar_bp):
  GET  /api/calendars                            – calendars for the token owner
  GET  /api/calendars/<id>/events               – events in a date range
"""
from collections import defaultdict
from datetime import datetime, date, timedelta
from flask import (
    Blueprint,
    render_template,
    redirect,
    url_for,
    flash,
    request,
    jsonify,
    abort,
    send_file,
)
from flask_login import login_required, current_user
from app.extensions import db
from app.models import Calendar, Event, User
from app.auth import token_required
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont

calendar_bp = Blueprint('calendar', __name__)
api_calendar_bp = Blueprint('api_calendar', __name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_dt(value: str) -> datetime:
    """Parse an HTML datetime-local input value (YYYY-MM-DDTHH:MM)."""
    return datetime.strptime(value, '%Y-%m-%dT%H:%M')


def _get_week_bounds(ref: date):
    """Return (monday, sunday) for the ISO week containing *ref*."""
    monday = ref - timedelta(days=ref.weekday())
    sunday = monday + timedelta(days=6)
    return monday, sunday


def _get_month_bounds(ref: date):
    """Return (first_day, last_day) for the month containing *ref*."""
    first = ref.replace(day=1)
    if first.month == 12:
        last = first.replace(day=31)
    else:
        last = first.replace(month=first.month + 1, day=1) - timedelta(days=1)
    return first, last


# ---------------------------------------------------------------------------
# Calendar CRUD views
# ---------------------------------------------------------------------------

@calendar_bp.route('/calendars')
@login_required
def list_calendars():
    """Show all calendars owned by or shared with the current user."""
    owned = current_user.owned_calendars.order_by(Calendar.name).all()
    shared = current_user.shared_calendars.order_by(Calendar.name).all()
    return render_template(
        'calendar/list.html',
        owned=owned,
        shared=shared,
    )


@calendar_bp.route('/calendars/new', methods=['GET', 'POST'])
@login_required
def new_calendar():
    """Create a new calendar."""
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        is_public = 'is_public' in request.form
        color = request.form.get('color', '#6366f1').strip()

        if not name:
            flash('Calendar name is required.', 'danger')
            return redirect(url_for('calendar.new_calendar'))

        cal = Calendar(
            owner_id=current_user.id,
            name=name,
            description=description or None,
            is_public=is_public,
            color=color,
        )
        db.session.add(cal)
        db.session.commit()
        flash(f"Calendar '{name}' created successfully.", 'success')
        return redirect(url_for('calendar.view_calendar', calendar_id=cal.id))

    return render_template('calendar/new_calendar.html')


@calendar_bp.route('/calendars/<int:calendar_id>')
@login_required
def view_calendar(calendar_id):
    """
    Main calendar view — supports ?view=day|week|month and ?date=YYYY-MM-DD.
    """
    cal = Calendar.query.get_or_404(calendar_id)

    if not cal.is_accessible_by(current_user):
        abort(403)

    # --- View mode ---
    view_mode = request.args.get('view', 'month')
    if view_mode not in ('day', 'week', 'month'):
        view_mode = 'month'

    # --- Reference date ---
    raw_date = request.args.get('date')
    try:
        ref = datetime.strptime(raw_date, '%Y-%m-%d').date() if raw_date else date.today()
    except ValueError:
        ref = date.today()

    # --- Compute display window ---
    if view_mode == 'day':
        start_d = ref
        end_d = ref
    elif view_mode == 'week':
        start_d, end_d = _get_week_bounds(ref)
    else:  # month
        start_d, end_d = _get_month_bounds(ref)

    start_dt = datetime(start_d.year, start_d.month, start_d.day, 0, 0, 0)
    end_dt = datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59)

    events = (
        cal.events
        .filter(
            Event.start_datetime <= end_dt,
            Event.end_datetime >= start_dt,
        )
        .order_by(Event.start_datetime)
        .all()
    )

    # Navigation targets
    if view_mode == 'day':
        prev_date = ref - timedelta(days=1)
        next_date = ref + timedelta(days=1)
    elif view_mode == 'week':
        prev_date = start_d - timedelta(weeks=1)
        next_date = start_d + timedelta(weeks=1)
    else:
        # previous / next month
        if ref.month == 1:
            prev_date = ref.replace(year=ref.year - 1, month=12, day=1)
        else:
            prev_date = ref.replace(month=ref.month - 1, day=1)
        if ref.month == 12:
            next_date = ref.replace(year=ref.year + 1, month=1, day=1)
        else:
            next_date = ref.replace(month=ref.month + 1, day=1)

    # For month grid: build a 6-week grid starting from Monday before 1st
    month_weeks = []
    if view_mode == 'month':
        grid_start = start_d - timedelta(days=start_d.weekday())
        for week_num in range(6):
            week = []
            for day_offset in range(7):
                d = grid_start + timedelta(days=week_num * 7 + day_offset)
                day_events = [e for e in events if e.start_datetime.date() <= d <= e.end_datetime.date()]
                week.append({'date': d, 'events': day_events, 'in_month': d.month == ref.month})
            month_weeks.append(week)

    # For week grid: build list of 7 days with their events
    week_days = []
    if view_mode == 'week':
        for i in range(7):
            d = start_d + timedelta(days=i)
            day_events = [e for e in events if e.start_datetime.date() <= d <= e.end_datetime.date()]
            week_days.append({'date': d, 'events': day_events})

    # Build activity summary: group by title, sum occurrences and total minutes
    summary_map = defaultdict(lambda: {'count': 0, 'total_minutes': 0})
    for event in events:
        duration_minutes = int((event.end_datetime - event.start_datetime).total_seconds() // 60)
        summary_map[event.title]['count'] += 1
        summary_map[event.title]['total_minutes'] += duration_minutes

    activity_summary = sorted(
        [
            {
                'title': title,
                'count': data['count'],
                'total_minutes': data['total_minutes'],
            }
            for title, data in summary_map.items()
        ],
        key=lambda x: x['total_minutes'],
        reverse=True,
    )

    return render_template(
        'calendar/view.html',
        cal=cal,
        events=events,
        view_mode=view_mode,
        ref=ref,
        start_d=start_d,
        end_d=end_d,
        prev_date=prev_date,
        next_date=next_date,
        month_weeks=month_weeks,
        week_days=week_days,
        today=date.today(),
        activity_summary=activity_summary,
    )


@calendar_bp.route('/calendars/<int:calendar_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_calendar(calendar_id):
    """Edit calendar metadata."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_editable_by(current_user):
        abort(403)

    # Get shared users and their can_edit status
    from app.models import calendar_shares
    shares = db.session.query(calendar_shares).filter_by(calendar_id=calendar_id).all()
    shared_users_data = []
    for s in shares:
        u = User.query.get(s.user_id)
        if u:
            shared_users_data.append({'user': u, 'can_edit': s.can_edit})

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        is_public = 'is_public' in request.form
        color = request.form.get('color', '#6366f1').strip()

        if not name:
            flash('Calendar name is required.', 'danger')
            return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))

        cal.name = name
        cal.description = description or None
        cal.is_public = is_public
        cal.color = color
        db.session.commit()
        flash('Calendar updated successfully.', 'success')
        return redirect(url_for('calendar.view_calendar', calendar_id=calendar_id))

    return render_template('calendar/edit_calendar.html', cal=cal, shared_users_data=shared_users_data)


@calendar_bp.route('/calendars/<int:calendar_id>/delete', methods=['POST'])
@login_required
def delete_calendar(calendar_id):
    """Delete a calendar and all its events."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_editable_by(current_user):
        abort(403)

    db.session.delete(cal)
    db.session.commit()
    flash(f"Calendar '{cal.name}' deleted.", 'info')
    return redirect(url_for('calendar.list_calendars'))


# ---------------------------------------------------------------------------
# Sharing management
# ---------------------------------------------------------------------------

@calendar_bp.route('/calendars/<int:calendar_id>/share', methods=['POST'])
@login_required
def share_calendar(calendar_id):
    """Share a private calendar with another registered user by username."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_editable_by(current_user):
        abort(403)

    username = request.form.get('username', '').strip()
    can_edit = 'can_edit' in request.form
    user = User.query.filter_by(username=username).first()
    if not user:
        flash(f"User '{username}' not found.", 'danger')
        return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))

    if user.id == current_user.id:
        flash('You already own this calendar.', 'warning')
        return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))

    if cal.shared_with.filter_by(id=user.id).first():
        flash(f"Calendar is already shared with '{username}'.", 'warning')
        return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))

    from app.models import calendar_shares
    stmt = calendar_shares.insert().values(calendar_id=cal.id, user_id=user.id, can_edit=can_edit)
    db.session.execute(stmt)
    db.session.commit()
    flash(f"Calendar shared with '{username}'.", 'success')
    return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))

@calendar_bp.route('/calendars/<int:calendar_id>/share/<int:user_id>/update', methods=['POST'])
@login_required
def update_share_permission(calendar_id, user_id):
    """Update a user's access to a shared calendar."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_editable_by(current_user):
        abort(403)

    user = User.query.get_or_404(user_id)
    if not cal.shared_with.filter_by(id=user.id).first():
        flash(f"'{user.username}' does not have access to this calendar.", 'warning')
        return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))

    can_edit = 'can_edit' in request.form
    from app.models import calendar_shares
    stmt = calendar_shares.update().where(
        calendar_shares.c.calendar_id == calendar_id,
        calendar_shares.c.user_id == user_id
    ).values(can_edit=can_edit)
    db.session.execute(stmt)
    db.session.commit()
    flash(f"Permissions updated for '{user.username}'.", 'success')
    return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))


@calendar_bp.route(
    '/calendars/<int:calendar_id>/unshare/<int:user_id>', methods=['POST']
)
@login_required
def unshare_calendar(calendar_id, user_id):
    """Revoke a user's access to a shared calendar."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_editable_by(current_user):
        abort(403)

    user = User.query.get_or_404(user_id)
    if not cal.shared_with.filter_by(id=user.id).first():
        flash(f"'{user.username}' does not have access to this calendar.", 'warning')
        return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))

    cal.shared_with.remove(user)
    db.session.commit()
    flash(f"Access revoked for '{user.username}'.", 'info')
    return redirect(url_for('calendar.edit_calendar', calendar_id=calendar_id))


# ---------------------------------------------------------------------------
# Event CRUD views
# ---------------------------------------------------------------------------

@calendar_bp.route('/calendars/<int:calendar_id>/events/new', methods=['GET', 'POST'])
@login_required
def new_event(calendar_id):
    """Create a new event within a calendar."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_editable_by(current_user):
        abort(403)

    all_users = User.query.filter(User.id != current_user.id).order_by(User.username).all()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        start_raw_list = request.form.getlist('start_datetime')
        end_raw_list = request.form.getlist('end_datetime')
        recurrence = request.form.get('recurrence', '').strip() or None
        color = request.form.get('color', '').strip() or None
        participant_ids = request.form.getlist('participants')  # list of user id strings

        errors = []
        if not title:
            errors.append('Event title is required.')

        if not start_raw_list or not end_raw_list or len(start_raw_list) != len(end_raw_list):
            errors.append('Invalid start or end date/time.')

        parsed_times = []
        if not errors:
            for s_raw, e_raw in zip(start_raw_list, end_raw_list):
                try:
                    s_dt = _parse_dt(s_raw)
                    e_dt = _parse_dt(e_raw)
                    if e_dt <= s_dt:
                        errors.append('End date/time must be after start date/time.')
                    parsed_times.append((s_dt, e_dt))
                except (ValueError, TypeError):
                    errors.append('Invalid date/time format.')

        if recurrence and recurrence not in Event.RECURRENCE_CHOICES:
            errors.append(f"Invalid recurrence: '{recurrence}'.")

        if errors:
            # unique errors
            for err in list(dict.fromkeys(errors)):
                flash(err, 'danger')
            return redirect(
                url_for('calendar.new_event', calendar_id=calendar_id)
            )

        participants = []
        for pid in participant_ids:
            try:
                u = User.query.get(int(pid))
                if u:
                    participants.append(u)
            except (ValueError, TypeError):
                pass

        first_event = None
        all_created_events = []
        for s_dt, e_dt in parsed_times:
            event = Event(
                calendar_id=calendar_id,
                title=title,
                description=description or None,
                start_datetime=s_dt,
                end_datetime=e_dt,
                recurrence=recurrence,
                color=color,
            )
            for p in participants:
                event.participants.append(p)
            db.session.add(event)
            all_created_events.append(event)
            if not first_event:
                first_event = event

        db.session.commit()
        flash(f"Event(s) '{title}' created.", 'success')

        if first_event:
            url = url_for('calendar.event_detail', calendar_id=calendar_id, event_id=first_event.id)
            if len(all_created_events) > 1:
                bulk_ids = ",".join([str(e.id) for e in all_created_events])
                url += f"?bulk_ids={bulk_ids}"
            return redirect(url)
        else:
            return redirect(url_for('calendar.view_calendar', calendar_id=calendar_id))

    # Pre-fill date from query string (e.g. when clicking a day cell)
    prefill_date = request.args.get('date', date.today().strftime('%Y-%m-%d'))

    return render_template(
        'calendar/new_event.html',
        cal=cal,
        all_users=all_users,
        prefill_date=prefill_date,
        recurrence_choices=Event.RECURRENCE_CHOICES,
    )


@calendar_bp.route('/calendars/<int:calendar_id>/events/<int:event_id>')
@login_required
def event_detail(calendar_id, event_id):
    """Show full event details."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_accessible_by(current_user):
        abort(403)

    event = Event.query.filter_by(id=event_id, calendar_id=calendar_id).first_or_404()
    can_edit = cal.is_editable_by(current_user)

    bulk_ids_raw = request.args.get('bulk_ids')
    bulk_events = []
    if bulk_ids_raw:
        try:
            ids = [int(x) for x in bulk_ids_raw.split(',')]
            bulk_events = Event.query.filter(Event.id.in_(ids), Event.calendar_id == calendar_id).order_by(Event.start_datetime).all()
        except ValueError:
            pass

    return render_template(
        'calendar/event_detail.html',
        cal=cal,
        event=event,
        can_edit=can_edit,
        bulk_events=bulk_events,
    )


@calendar_bp.route(
    '/calendars/<int:calendar_id>/events/<int:event_id>/edit',
    methods=['GET', 'POST'],
)
@login_required
def edit_event(calendar_id, event_id):
    """Edit an existing event."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_editable_by(current_user):
        abort(403)

    event = Event.query.filter_by(id=event_id, calendar_id=calendar_id).first_or_404()
    all_users = User.query.filter(User.id != current_user.id).order_by(User.username).all()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        start_raw = request.form.get('start_datetime', '')
        end_raw = request.form.get('end_datetime', '')
        recurrence = request.form.get('recurrence', '').strip() or None
        color = request.form.get('color', '').strip() or None
        participant_ids = request.form.getlist('participants')

        errors = []
        if not title:
            errors.append('Event title is required.')

        start_dt = end_dt = None
        try:
            start_dt = _parse_dt(start_raw)
        except (ValueError, TypeError):
            errors.append('Invalid start date/time.')
        try:
            end_dt = _parse_dt(end_raw)
        except (ValueError, TypeError):
            errors.append('Invalid end date/time.')

        if start_dt and end_dt and end_dt <= start_dt:
            errors.append('End date/time must be after start date/time.')

        if recurrence and recurrence not in Event.RECURRENCE_CHOICES:
            errors.append(f"Invalid recurrence: '{recurrence}'.")

        if errors:
            for err in errors:
                flash(err, 'danger')
            return redirect(
                url_for(
                    'calendar.edit_event',
                    calendar_id=calendar_id,
                    event_id=event_id,
                )
            )

        event.title = title
        event.description = description or None
        event.start_datetime = start_dt
        event.end_datetime = end_dt
        event.recurrence = recurrence
        event.color = color

        # Update participants
        event.participants.clear()
        for pid in participant_ids:
            try:
                u = User.query.get(int(pid))
                if u:
                    event.participants.append(u)
            except (ValueError, TypeError):
                pass

        db.session.commit()
        flash(f"Event '{event.title}' updated.", 'success')
        return redirect(
            url_for('calendar.event_detail', calendar_id=calendar_id, event_id=event_id)
        )

    return render_template(
        'calendar/edit_event.html',
        cal=cal,
        event=event,
        all_users=all_users,
        recurrence_choices=Event.RECURRENCE_CHOICES,
    )


@calendar_bp.route(
    '/calendars/<int:calendar_id>/events/<int:event_id>/delete',
    methods=['POST'],
)
@login_required
def delete_event(calendar_id, event_id):
    """Delete an event."""
    cal = Calendar.query.get_or_404(calendar_id)
    if not cal.is_editable_by(current_user):
        abort(403)

    event = Event.query.filter_by(id=event_id, calendar_id=calendar_id).first_or_404()
    title = event.title
    db.session.delete(event)
    db.session.commit()
    flash(f"Event '{title}' deleted.", 'info')
    return redirect(url_for('calendar.view_calendar', calendar_id=calendar_id))


# ---------------------------------------------------------------------------
# JSON API endpoints
# ---------------------------------------------------------------------------

@api_calendar_bp.route('/api/calendars', methods=['GET'])
@token_required
def api_list_calendars(user):
    """
    GET /api/calendars
    Returns all calendars owned by or shared with the authenticated token user.
    """
    owned = user.owned_calendars.all()
    shared = user.shared_calendars.all()

    def cal_dict(c):
        return {
            'id': c.id,
            'name': c.name,
            'description': c.description,
            'is_public': c.is_public,
            'color': c.color,
            'owner': c.owner.username,
            'created_at': c.created_at.isoformat(),
        }

    return jsonify({
        'owned': [cal_dict(c) for c in owned],
        'shared': [cal_dict(c) for c in shared],
    }), 200


@api_calendar_bp.route('/api/calendars/<int:calendar_id>/events', methods=['GET'])
@token_required
def api_get_events(user, calendar_id):
    """
    GET /api/calendars/<calendar_id>/events?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD
    Returns events within the given date range.
    Enforces privacy: public calendars are open; private calendars require
    the token owner to be the calendar owner or a shared user.
    """
    cal = Calendar.query.get_or_404(calendar_id)

    if not cal.is_accessible_by(user):
        return jsonify({'error': 'Access denied to this calendar.'}), 403

    start_raw = request.args.get('start_date')
    end_raw = request.args.get('end_date')

    try:
        start_dt = datetime.strptime(start_raw, '%Y-%m-%d') if start_raw else None
    except ValueError:
        return jsonify({'error': "Invalid start_date format. Expected YYYY-MM-DD."}), 400

    try:
        end_dt = datetime.strptime(end_raw, '%Y-%m-%d') if end_raw else None
        if end_dt:
            # Include the full final day
            end_dt = end_dt.replace(hour=23, minute=59, second=59)
    except ValueError:
        return jsonify({'error': "Invalid end_date format. Expected YYYY-MM-DD."}), 400

    query = cal.events
    if start_dt:
        query = query.filter(Event.end_datetime >= start_dt)
    if end_dt:
        query = query.filter(Event.start_datetime <= end_dt)

    events = query.order_by(Event.start_datetime).all()

    return jsonify({
        'calendar_id': cal.id,
        'calendar_name': cal.name,
        'events': [e.to_dict() for e in events],
    }), 200

@api_calendar_bp.route('/api/calendars/<int:calendar_id>/image', methods=['GET'])
@token_required
def api_calendar_image(user, calendar_id):
    """
    GET /api/calendars/<calendar_id>/image
    Returns an 840x400 black and white PNG image of the whole month calendar view.
    Accepts ?date=YYYY-MM or ?date=YYYY-MM-DD to specify the month.
    """
    cal = Calendar.query.get_or_404(calendar_id)

    if not cal.is_accessible_by(user):
        return jsonify({'error': 'Access denied to this calendar.'}), 403

    raw_date = request.args.get('date')
    try:
        if raw_date:
            if len(raw_date) == 7:
                ref_date = datetime.strptime(raw_date, '%Y-%m').date()
            else:
                ref_date = datetime.strptime(raw_date, '%Y-%m-%d').date()
        else:
            ref_date = date.today()
    except ValueError:
        ref_date = date.today()

    start_d, end_d = _get_month_bounds(ref_date)
    start_dt = datetime(start_d.year, start_d.month, start_d.day, 0, 0, 0)
    end_dt = datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59)

    events = cal.events.filter(
        Event.start_datetime <= end_dt,
        Event.end_datetime >= start_dt,
    ).order_by(Event.start_datetime).all()
    IMAGE_WIDTH = 800
    IMAGE_HEIGHT = 480

    img = Image.new('L', (IMAGE_WIDTH, IMAGE_HEIGHT), color=255)
    draw = ImageDraw.Draw(img)

    try:
        import os
        font_path = os.path.join(os.path.dirname(__file__), 'fonts', 'DejaVuSans.ttf')
        font = ImageFont.truetype(font_path, 14)
        title_font = ImageFont.truetype(font_path, 20)
    except IOError:
        font = ImageFont.load_default()
        title_font = ImageFont.load_default()

    header_text = f"{cal.name} - {ref_date.strftime('%B %Y')}"
    draw.text((10, 10), header_text, font=title_font, fill=0)

    days_of_week = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    col_w = IMAGE_WIDTH / 7
    row_h = (IMAGE_HEIGHT - 40) / 7

    for i, day_name in enumerate(days_of_week):
        x = i * col_w
        y = 40
        draw.rectangle([x, y, x + col_w, y + row_h], outline=0)
        draw.text((x + 5, y + 5), day_name, font=font, fill=0)

    grid_start = start_d - timedelta(days=start_d.weekday())
    for row in range(6):
        for col in range(7):
            d = grid_start + timedelta(days=row * 7 + col)
            x = col * col_w
            y = 40 + (row + 1) * row_h

            draw.rectangle([x, y, x + col_w, y + row_h], outline=0)

            day_text = str(d.day)
            if d.month != ref_date.month:
                day_text = f"({day_text})"
            draw.text((x + 5, y + 5), day_text, font=font, fill=0)

            day_events = [e for e in events if e.start_datetime.date() <= d <= e.end_datetime.date()]
            event_y = y + 25
            for i, e in enumerate(day_events[:2]):
                draw.text((x + 5, event_y), f"- {e.title[:12]}", font=font, fill=0)
                event_y += 15
            if len(day_events) > 2:
                draw.text((x + 5, event_y), f"+{len(day_events)-2} more", font=font, fill=0)

    img_io = BytesIO()
    img.save(img_io, 'PNG')
    img_io.seek(0)

    return send_file(img_io, mimetype='image/png')
