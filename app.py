from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from flask_mysqldb import MySQL
from flask_bcrypt import Bcrypt
from config import Config
from datetime import datetime, timedelta, date
import MySQLdb.cursors
import re
import json
from functools import wraps

app = Flask(__name__)
app.config.from_object(Config)

mysql = MySQL(app)
bcrypt = Bcrypt(app)

# Login required decorator
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'loggedin' not in session:
            flash('Please login to access this page', 'danger')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# Doctor role required decorator
def doctor_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'loggedin' not in session or session.get('role') != 'doctor':
            flash('Access denied. Doctor privileges required.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# Patient role required decorator
def patient_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'loggedin' not in session or session.get('role') != 'patient':
            flash('Access denied. Patient privileges required.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# Home page
@app.route('/')
def index():
    return render_template('index.html')

# Signup route
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        # Get form data
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        role = request.form['role']
        phone = request.form.get('phone', '')
        
        # Validate email
        if not re.match(r'[^@]+@[^@]+\.[^@]+', email):
            flash('Invalid email address!', 'danger')
            return redirect(url_for('signup'))
        
        # Check if user already exists
        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cursor.execute('SELECT * FROM users WHERE email = %s', (email,))
        account = cursor.fetchone()
        
        if account:
            flash('Email already exists!', 'danger')
            return redirect(url_for('signup'))
        elif not name or not email or not password:
            flash('Please fill out all fields!', 'danger')
            return redirect(url_for('signup'))
        else:
            # Hash password
            hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')
            
            # Insert user into database
            cursor.execute('''
                INSERT INTO users (name, email, password, role, phone, created_at) 
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (name, email, hashed_password, role, phone, datetime.now()))
            mysql.connection.commit()
            
            # Get the new user ID
            user_id = cursor.lastrowid
            
            # If role is doctor, create empty doctor profile (not completed)
            if role == 'doctor':
                cursor.execute('''
                    INSERT INTO doctor_profiles 
                    (user_id, name, email, phone, completed, created_at) 
                    VALUES (%s, %s, %s, %s, %s, %s)
                ''', (user_id, name, email, phone, False, datetime.now()))
                mysql.connection.commit()
            
            flash('Registration successful! Please login.', 'success')
            return redirect(url_for('login'))
    
    return render_template('signup.html')

# Login route
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']  # This is email
        password = request.form['password']
        
        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cursor.execute('SELECT * FROM users WHERE email = %s', (username,))
        user = cursor.fetchone()
        
        if user and bcrypt.check_password_hash(user['password'], password):
            # Create session
            session['loggedin'] = True
            session['id'] = user['id']
            session['email'] = user['email']
            session['name'] = user['name']
            session['role'] = user['role']
            session['phone'] = user.get('phone', '')
            
            flash(f'Welcome {user["name"]}!', 'success')
            
            # Check if doctor needs to complete profile
            if user['role'] == 'doctor':
                cursor.execute('SELECT * FROM doctor_profiles WHERE user_id = %s', (user['id'],))
                profile = cursor.fetchone()
                if not profile or not profile.get('completed'):
                    return redirect(url_for('doctor_profile_setup'))
            
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid email or password!', 'danger')
    
    return render_template('login.html')

# Dashboard route
@app.route('/dashboard')
@login_required
def dashboard():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    if session['role'] == 'doctor':
        # Check if doctor profile is completed
        cursor.execute('SELECT * FROM doctor_profiles WHERE user_id = %s', (session['id'],))
        profile = cursor.fetchone()
        
        if not profile or not profile.get('completed'):
            return redirect(url_for('doctor_profile_setup'))
        
        # Get today's appointments count
        today = datetime.now().date()
        cursor.execute('''
            SELECT COUNT(*) as count FROM appointments 
            WHERE doctor_id = %s AND (appointment_date = %s OR rescheduled_date = %s)
            AND status IN ('confirmed', 'pending')
        ''', (session['id'], today, today))
        today_count = cursor.fetchone()['count']
        
        # Get pending appointments count
        cursor.execute('''
            SELECT COUNT(*) as count FROM appointments 
            WHERE doctor_id = %s AND status = 'pending'
        ''', (session['id'],))
        pending_count = cursor.fetchone()['count']
        
        # Get confirmed appointments count
        cursor.execute('''
            SELECT COUNT(*) as count FROM appointments 
            WHERE doctor_id = %s AND status = 'confirmed'
        ''', (session['id'],))
        confirmed_count = cursor.fetchone()['count']
        
        # Get completed appointments count
        cursor.execute('''
            SELECT COUNT(*) as count FROM appointments 
            WHERE doctor_id = %s AND status = 'completed'
        ''', (session['id'],))
        completed_count = cursor.fetchone()['count']
        
        # Get total appointments
        cursor.execute('''
            SELECT COUNT(*) as count FROM appointments 
            WHERE doctor_id = %s
        ''', (session['id'],))
        total_count = cursor.fetchone()['count']
        
        # Get recent appointments for dashboard
        cursor.execute('''
            SELECT a.*, u.name as patient_name, u.phone as patient_phone
            FROM appointments a 
            JOIN users u ON a.patient_id = u.id 
            WHERE a.doctor_id = %s 
            ORDER BY a.created_at DESC
            LIMIT 5
        ''', (session['id'],))
        recent_appointments = cursor.fetchall()
        
        return render_template('dashboard.html', 
                             profile=profile,
                             today_count=today_count,
                             pending_count=pending_count,
                             confirmed_count=confirmed_count,
                             completed_count=completed_count,
                             total_count=total_count,
                             recent_appointments=recent_appointments,
                             now=datetime.now())
    
    elif session['role'] == 'patient':
        # Get patient's appointments
        cursor.execute('''
            SELECT a.*, u.name as doctor_name, u.email as doctor_email,
                   dp.specialization, dp.department
            FROM appointments a 
            JOIN users u ON a.doctor_id = u.id 
            LEFT JOIN doctor_profiles dp ON u.id = dp.user_id
            WHERE a.patient_id = %s 
            ORDER BY a.created_at DESC
            LIMIT 5
        ''', (session['id'],))
        recent_appointments = cursor.fetchall()
        
        # Get counts
        cursor.execute('SELECT COUNT(*) as count FROM appointments WHERE patient_id = %s', (session['id'],))
        total_count = cursor.fetchone()['count']
        
        cursor.execute('''
            SELECT COUNT(*) as count FROM appointments 
            WHERE patient_id = %s AND status IN ('pending', 'confirmed', 'rescheduled')
            AND (COALESCE(rescheduled_date, appointment_date) >= CURDATE())
        ''', (session['id'],))
        upcoming_count = cursor.fetchone()['count']
        
        return render_template('dashboard.html',
                             recent_appointments=recent_appointments,
                             total_count=total_count,
                             upcoming_count=upcoming_count,
                             now=datetime.now())
    
    return redirect(url_for('login'))

# ==================== DOCTOR ROUTES ====================

# Doctor Profile Setup (First Time)
@app.route('/doctor/profile-setup', methods=['GET', 'POST'])
@login_required
@doctor_required
def doctor_profile_setup():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Get existing profile
    cursor.execute('SELECT * FROM doctor_profiles WHERE user_id = %s', (session['id'],))
    profile = cursor.fetchone()
    
    if request.method == 'POST':
        # Get form data
        name = request.form.get('name', session['name'])
        phone = request.form.get('phone', session.get('phone', ''))
        date_of_birth = request.form.get('date_of_birth', '')
        gender = request.form.get('gender', '')
        specialization = request.form.get('specialization', '')
        department = request.form.get('department', '')
        qualification = request.form.get('qualification', '')
        experience = request.form.get('experience', '')
        license_number = request.form.get('license_number', '')
        joining_date = request.form.get('joining_date', '')
        address = request.form.get('address', '')
        
        # Validate required fields
        if not specialization or not department or not qualification:
            flash('Please fill all required fields (Specialization, Department, Qualification)', 'danger')
            return redirect(url_for('doctor_profile_setup'))
        
        if profile:
            # Update existing profile
            cursor.execute('''
                UPDATE doctor_profiles SET
                name = %s, phone = %s, date_of_birth = %s, gender = %s,
                specialization = %s, department = %s, qualification = %s,
                experience = %s, license_number = %s, joining_date = %s,
                address = %s, completed = 1, updated_at = %s
                WHERE user_id = %s
            ''', (name, phone, date_of_birth, gender, specialization, department,
                  qualification, experience, license_number, joining_date,
                  address, datetime.now(), session['id']))
        else:
            # Insert new profile
            cursor.execute('''
                INSERT INTO doctor_profiles
                (user_id, name, email, phone, date_of_birth, gender,
                 specialization, department, qualification, experience,
                 license_number, joining_date, address, completed, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, %s, %s)
            ''', (session['id'], name, session['email'], phone, date_of_birth, gender,
                  specialization, department, qualification, experience,
                  license_number, joining_date, address, datetime.now(), datetime.now()))
        
        mysql.connection.commit()
        
        # Update user name if changed
        if name != session['name']:
            cursor.execute('UPDATE users SET name = %s WHERE id = %s', (name, session['id']))
            mysql.connection.commit()
            session['name'] = name
        
        flash('Profile completed successfully!', 'success')
        return redirect(url_for('dashboard'))
    
    return render_template('doctor/profile_setup.html', profile=profile)

# Doctor Availability
@app.route('/doctor/availability', methods=['GET', 'POST'])
@login_required
@doctor_required
def doctor_availability():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Get doctor profile
    cursor.execute('SELECT * FROM doctor_profiles WHERE user_id = %s', (session['id'],))
    profile = cursor.fetchone()
    
    # Get all schedules for this doctor
    cursor.execute('''
        SELECT * FROM doctor_schedules 
        WHERE doctor_id = %s 
        ORDER BY start_date DESC
    ''', (session['id'],))
    schedules = cursor.fetchall()
    
    # Parse JSON days for each schedule
    for schedule in schedules:
        if schedule['days_json']:
            if isinstance(schedule['days_json'], str):
                schedule['days'] = json.loads(schedule['days_json'])
            else:
                schedule['days'] = schedule['days_json']
        else:
            schedule['days'] = []
    
    if request.method == 'POST':
        action = request.form.get('action', '')
        
        if action == 'add' or action == 'update':
            week_start = request.form.get('week_start')
            days_data = request.form.get('days_data')
            
            if not week_start or not days_data:
                flash('Please select week start date and fill schedule', 'danger')
                return redirect(url_for('doctor_availability'))
            
            # Calculate end date (week_start + 5 days = Saturday)
            start_date = datetime.strptime(week_start, '%Y-%m-%d')
            end_date = start_date + timedelta(days=5)
            end_date_str = end_date.strftime('%Y-%m-%d')
            
            # Parse days data
            days = json.loads(days_data)
            
            # Check if schedule already exists for this week
            cursor.execute('''
                SELECT id FROM doctor_schedules 
                WHERE doctor_id = %s AND start_date = %s
            ''', (session['id'], week_start))
            existing = cursor.fetchone()
            
            if action == 'add' and existing:
                flash('Schedule already exists for this week', 'danger')
                return redirect(url_for('doctor_availability'))
            
            if action == 'add':
                # Insert new schedule
                cursor.execute('''
                    INSERT INTO doctor_schedules
                    (doctor_id, doctor_name, department, specialization, week_number,
                     start_date, end_date, days_json, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ''', (session['id'], profile['name'], profile['department'], 
                      profile['specialization'], start_date.isocalendar()[1],
                      week_start, end_date_str, json.dumps(days), datetime.now()))
                flash('Schedule added successfully!', 'success')
                
            elif action == 'update':
                schedule_id = request.form.get('schedule_id')
                cursor.execute('''
                    UPDATE doctor_schedules SET
                    days_json = %s, updated_at = %s
                    WHERE id = %s AND doctor_id = %s
                ''', (json.dumps(days), datetime.now(), schedule_id, session['id']))
                flash('Schedule updated successfully!', 'success')
            
            mysql.connection.commit()
            
        elif action == 'delete':
            schedule_id = request.form.get('schedule_id')
            cursor.execute('DELETE FROM doctor_schedules WHERE id = %s AND doctor_id = %s', 
                         (schedule_id, session['id']))
            mysql.connection.commit()
            flash('Schedule deleted successfully!', 'success')
        
        return redirect(url_for('doctor_availability'))
    
    return render_template('doctor/availability.html', profile=profile, schedules=schedules)

# Doctor Appointments
@app.route('/doctor/appointments')
@login_required
@doctor_required
def doctor_appointments():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Get filter parameters
    status_filter = request.args.get('status', 'all')
    
    # Get doctor profile
    cursor.execute('SELECT * FROM doctor_profiles WHERE user_id = %s', (session['id'],))
    profile = cursor.fetchone()
    
    # Base query
    query = '''
        SELECT a.*, u.name as patient_name, u.email as patient_email, u.phone as patient_phone
        FROM appointments a 
        JOIN users u ON a.patient_id = u.id 
        WHERE a.doctor_id = %s
    '''
    params = [session['id']]
    
    # Apply filters
    if status_filter != 'all':
        if status_filter == 'today':
            today = datetime.now().strftime('%Y-%m-%d')
            query += " AND (a.appointment_date = %s OR a.rescheduled_date = %s)"
            params.extend([today, today])
        elif status_filter == 'upcoming':
            today = datetime.now().strftime('%Y-%m-%d')
            query += " AND (a.appointment_date >= %s OR a.rescheduled_date >= %s) AND a.status IN ('pending', 'confirmed', 'rescheduled')"
            params.extend([today, today])
        else:
            query += " AND a.status = %s"
            params.append(status_filter)
    
    query += " ORDER BY a.appointment_date DESC, a.appointment_time DESC"
    
    cursor.execute(query, params)
    appointments = cursor.fetchall()
    
    # Get stats
    cursor.execute('''
        SELECT 
            COUNT(*) as total,
            SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending,
            SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) as confirmed,
            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) as completed,
            SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) as cancelled,
            SUM(CASE WHEN status = 'rescheduled' THEN 1 ELSE 0 END) as rescheduled
        FROM appointments 
        WHERE doctor_id = %s
    ''', (session['id'],))
    stats = cursor.fetchone()
    
    # Today's count
    today = datetime.now().strftime('%Y-%m-%d')
    cursor.execute('''
        SELECT COUNT(*) as count FROM appointments 
        WHERE doctor_id = %s AND (appointment_date = %s OR rescheduled_date = %s)
        AND status IN ('confirmed', 'pending', 'rescheduled')
    ''', (session['id'], today, today))
    stats['today'] = cursor.fetchone()['count']
    
    return render_template('doctor/appointments.html', 
                         appointments=appointments, 
                         stats=stats,
                         profile=profile,
                         current_filter=status_filter)

# Update appointment status
@app.route('/doctor/appointment/<int:appointment_id>/<string:action>')
@login_required
@doctor_required
def update_appointment_status(appointment_id, action):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Map action to status
    status_map = {
        'confirm': 'confirmed',
        'cancel': 'cancelled',
        'complete': 'completed',
        'pending': 'pending'
    }
    
    if action not in status_map:
        flash('Invalid action', 'danger')
        return redirect(url_for('doctor_appointments'))
    
    new_status = status_map[action]
    
    # Verify appointment belongs to this doctor
    cursor.execute('''
        UPDATE appointments 
        SET status = %s, updated_at = %s
        WHERE id = %s AND doctor_id = %s
    ''', (new_status, datetime.now(), appointment_id, session['id']))
    mysql.connection.commit()
    
    flash(f'Appointment {new_status} successfully!', 'success')
    return redirect(url_for('doctor_appointments'))

# Get all schedules for a doctor (for patient booking)
@app.route('/doctor/all-schedules/<int:doctor_id>')
@login_required
def get_all_doctor_schedules(doctor_id):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Get all schedules for this doctor (past and future)
    cursor.execute('''
        SELECT * FROM doctor_schedules 
        WHERE doctor_id = %s 
        ORDER BY start_date DESC
    ''', (doctor_id,))
    
    schedules_data = cursor.fetchall()
    
    if not schedules_data:
        return jsonify({'success': False, 'message': 'No schedules found'})
    
    schedules = []
    today = datetime.now().date()
    
    for schedule in schedules_data:
        # Parse days
        days = json.loads(schedule['days_json'])
        
        # Count morning and evening slots
        morning_slots = 0
        evening_slots = 0
        available_days = 0
        
        for day in days:
            if day.get('availability') == 'available' and day.get('date') >= today.strftime('%Y-%m-%d'):
                available_days += 1
                if day.get('morningStart') and day.get('morningEnd'):
                    morning_slots += 1
                if day.get('eveningStart') and day.get('eveningEnd'):
                    evening_slots += 1
        
        schedules.append({
            'id': schedule['id'],
            'week_number': schedule['week_number'],
            'start_date': schedule['start_date'].strftime('%Y-%m-%d') if schedule['start_date'] else '',
            'end_date': schedule['end_date'].strftime('%Y-%m-%d') if schedule['end_date'] else '',
            'days': days,
            'available_days': available_days,
            'morning_slots': f"{morning_slots} days" if morning_slots > 0 else "None",
            'evening_slots': f"{evening_slots} days" if evening_slots > 0 else "None"
        })
    
    return jsonify({'success': True, 'schedules': schedules})

# Get doctor's weekly schedule for patient booking (AJAX)
@app.route('/doctor/schedule/<int:doctor_id>')
@login_required
def get_doctor_schedule(doctor_id):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Get current week's schedule
    today = datetime.now().date()
    cursor.execute('''
        SELECT * FROM doctor_schedules 
        WHERE doctor_id = %s AND end_date >= %s
        ORDER BY start_date
        LIMIT 1
    ''', (doctor_id, today))
    
    schedule = cursor.fetchone()
    
    if not schedule:
        return jsonify({'success': False, 'message': 'No schedule available'})
    
    # Parse days
    days = json.loads(schedule['days_json'])
    
    # Filter only available days from today onwards
    available_days = []
    for day in days:
        if day.get('date') >= today.strftime('%Y-%m-%d') and day.get('availability') == 'available':
            available_days.append({
                'date': day.get('date'),
                'day': day.get('day'),
                'morning_start': day.get('morningStart'),
                'morning_end': day.get('morningEnd'),
                'evening_start': day.get('eveningStart'),
                'evening_end': day.get('eveningEnd'),
                'block': day.get('block'),
                'room': day.get('roomNo')
            })
    
    return jsonify({'success': True, 'days': available_days})

# Get available time slots for a specific date (30-minute intervals)
@app.route('/doctor/time-slots/<int:doctor_id>/<date>')
@login_required
def get_time_slots(doctor_id, date):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Get schedule for this date
    cursor.execute('''
        SELECT * FROM doctor_schedules 
        WHERE doctor_id = %s AND start_date <= %s AND end_date >= %s
    ''', (doctor_id, date, date))
    
    schedule = cursor.fetchone()
    
    if not schedule:
        return jsonify({'success': False, 'message': 'No schedule for this date'})
    
    # Parse days
    days = json.loads(schedule['days_json'])
    
    # Find the day for this date
    day_data = None
    for day in days:
        if day.get('date') == date:
            day_data = day
            break
    
    if not day_data or day_data.get('availability') != 'available':
        return jsonify({'success': False, 'message': 'Doctor not available on this date'})
    
    # Generate 30-minute slots with correct AM/PM format
    all_slots = []
    
    # Debug print to check input times
    print(f"Morning: {day_data.get('morningStart')} - {day_data.get('morningEnd')}")
    print(f"Evening: {day_data.get('eveningStart')} - {day_data.get('eveningEnd')}")
    
    # Morning slots (AM)
    if day_data.get('morningStart') and day_data.get('morningEnd'):
        morning_slots = generate_time_slots(day_data['morningStart'], day_data['morningEnd'])
        all_slots.extend([{'time': slot, 'period': 'morning'} for slot in morning_slots])
        print(f"Morning slots generated: {morning_slots}")
    
    # Evening slots (PM)
    if day_data.get('eveningStart') and day_data.get('eveningEnd'):
        evening_slots = generate_time_slots(day_data['eveningStart'], day_data['eveningEnd'])
        all_slots.extend([{'time': slot, 'period': 'evening'} for slot in evening_slots])
        print(f"Evening slots generated: {evening_slots}")
    
    # Get booked slots
    cursor.execute('''
        SELECT appointment_time FROM appointments 
        WHERE doctor_id = %s AND appointment_date = %s 
        AND status IN ('confirmed', 'pending', 'rescheduled')
    ''', (doctor_id, date))
    
    booked = cursor.fetchall()
    booked_times = [b['appointment_time'] for b in booked]
    
    # Filter available slots
    available_slots = [slot for slot in all_slots if slot['time'] not in booked_times]
    
    return jsonify({
        'success': True, 
        'slots': available_slots,
        'block': day_data.get('block', ''),
        'room': day_data.get('roomNo', '')
    })

def generate_time_slots(start, end):
    """
    Generate 30-minute time slots in AM/PM format
    Example: 09:00 -> 09:00 AM, 13:00 -> 01:00 PM, 14:30 -> 02:30 PM
    """
    slots = []
    
    try:
        # Parse times (format: "09:00" or "13:00")
        start_parts = start.split(':')
        end_parts = end.split(':')
        
        start_hour = int(start_parts[0])
        start_min = int(start_parts[1])
        end_hour = int(end_parts[0])
        end_min = int(end_parts[1])
        
        # Create current time as minutes since midnight for easier comparison
        current_total_minutes = start_hour * 60 + start_min
        end_total_minutes = end_hour * 60 + end_min
        
        while current_total_minutes < end_total_minutes:
            # Calculate hour and minute
            hour_24 = current_total_minutes // 60
            minute = current_total_minutes % 60
            
            # Determine AM/PM based on 24-hour format
            if hour_24 < 12:
                period = 'AM'
                display_hour = hour_24 if hour_24 != 0 else 12
            elif hour_24 == 12:
                period = 'PM'
                display_hour = 12
            else:
                period = 'PM'
                display_hour = hour_24 - 12
            
            # Format time with leading zeros
            time_str = f"{display_hour:02d}:{minute:02d} {period}"
            slots.append(time_str)
            
            # Add 30 minutes
            current_total_minutes += 30
            
            # Safety check to prevent infinite loop
            if len(slots) > 48:  # Max 24 hours * 2 slots per hour
                break
                
    except Exception as e:
        print(f"Error generating time slots: {e}")
        return []
    
    return slots

# ==================== PATIENT ROUTES ====================

# Search doctors (AJAX)
@app.route('/patient/search-doctors')
@login_required
@patient_required
def search_doctors():
    query = request.args.get('q', '')
    
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    if query:
        cursor.execute('''
            SELECT u.id, u.name, u.email, u.phone,
                   dp.specialization, dp.department, dp.qualification, dp.experience
            FROM users u 
            JOIN doctor_profiles dp ON u.id = dp.user_id
            WHERE u.role = 'doctor' AND dp.completed = 1
            AND (u.name LIKE %s OR dp.specialization LIKE %s OR dp.department LIKE %s)
            ORDER BY u.name
            LIMIT 10
        ''', (f'%{query}%', f'%{query}%', f'%{query}%'))
    else:
        cursor.execute('''
            SELECT u.id, u.name, u.email, u.phone,
                   dp.specialization, dp.department, dp.qualification, dp.experience
            FROM users u 
            JOIN doctor_profiles dp ON u.id = dp.user_id
            WHERE u.role = 'doctor' AND dp.completed = 1
            ORDER BY u.name
            LIMIT 10
        ''')
    
    doctors = cursor.fetchall()
    return jsonify({'success': True, 'doctors': doctors})

# Book appointment page
@app.route('/patient/book', methods=['GET', 'POST'])
@login_required
@patient_required
def book_appointment():
    if request.method == 'POST':
        doctor_id = request.form.get('doctor_id')
        appointment_date = request.form.get('appointment_date')
        appointment_time = request.form.get('appointment_time')  # This now includes AM/PM
        time_period = request.form.get('time_period')
        reason = request.form.get('reason', '')
        
        # Validate
        if not all([doctor_id, appointment_date, appointment_time]):
            flash('Please select doctor, date and time', 'danger')
            return redirect(url_for('book_appointment'))
        
        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        
        # Check if slot is still available
        cursor.execute('''
            SELECT * FROM appointments 
            WHERE doctor_id = %s AND appointment_date = %s AND appointment_time = %s
            AND status IN ('confirmed', 'pending', 'rescheduled')
        ''', (doctor_id, appointment_date, appointment_time))
        
        if cursor.fetchone():
            flash('This time slot is no longer available!', 'danger')
            return redirect(url_for('book_appointment'))
        
        # Get doctor name
        cursor.execute('SELECT name FROM users WHERE id = %s', (doctor_id,))
        doctor = cursor.fetchone()
        
        # Generate appointment number
        import random
        app_number = f"APT{random.randint(100000, 999999)}"
        
        # Store the time in AM/PM format as is
        appointment_time_value = appointment_time
        
        # Create appointment datetime for sorting (convert to 24-hour format for storage)
        # Parse the AM/PM time to 24-hour format
        try:
            time_parts = appointment_time.split()
            if len(time_parts) == 2:
                time_str = time_parts[0]
                period = time_parts[1]
                
                hour_min = time_str.split(':')
                hour = int(hour_min[0])
                minute = int(hour_min[1])
                
                # Convert to 24-hour
                if period == 'PM' and hour != 12:
                    hour += 12
                elif period == 'AM' and hour == 12:
                    hour = 0
                
                # Format for datetime
                app_datetime = f"{appointment_date} {hour:02d}:{minute:02d}:00"
            else:
                app_datetime = f"{appointment_date} 00:00:00"
        except:
            app_datetime = f"{appointment_date} 00:00:00"
        
        # Insert appointment
        cursor.execute('''
            INSERT INTO appointments
            (patient_id, doctor_id, patient_name, doctor_name, appointment_date,
             appointment_time, appointment_datetime, time_period, reason,
             status, appointment_number, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (session['id'], doctor_id, session['name'], doctor['name'],
              appointment_date, appointment_time_value, app_datetime, time_period,
              reason, 'pending', app_number, datetime.now(), datetime.now()))
        
        mysql.connection.commit()
        flash('Appointment booked successfully!', 'success')
        return redirect(url_for('my_appointments'))
    
    return render_template('patient/book_appointment.html', now=datetime.now())

# My appointments
@app.route('/patient/my-appointments')
@login_required
@patient_required
def my_appointments():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Get filter
    status_filter = request.args.get('status', 'all')
    
    # Base query
    query = '''
        SELECT a.*, u.name as doctor_name, u.email as doctor_email, u.phone as doctor_phone,
               dp.specialization, dp.department
        FROM appointments a 
        JOIN users u ON a.doctor_id = u.id 
        LEFT JOIN doctor_profiles dp ON u.id = dp.user_id
        WHERE a.patient_id = %s
    '''
    params = [session['id']]
    
    # Apply filter
    if status_filter != 'all':
        if status_filter == 'upcoming':
            today = datetime.now().strftime('%Y-%m-%d')
            query += " AND (a.appointment_date >= %s OR a.rescheduled_date >= %s) AND a.status IN ('pending', 'confirmed', 'rescheduled')"
            params.extend([today, today])
        else:
            query += " AND a.status = %s"
            params.append(status_filter)
    
    query += " ORDER BY a.created_at DESC"
    
    cursor.execute(query, params)
    appointments = cursor.fetchall()
    
    # Get stats
    cursor.execute('''
        SELECT 
            COUNT(*) as total,
            SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending,
            SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) as confirmed,
            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) as completed,
            SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) as cancelled,
            SUM(CASE WHEN status = 'rescheduled' THEN 1 ELSE 0 END) as rescheduled
        FROM appointments 
        WHERE patient_id = %s
    ''', (session['id'],))
    stats = cursor.fetchone()
    
    # Upcoming count
    today = datetime.now().strftime('%Y-%m-%d')
    cursor.execute('''
        SELECT COUNT(*) as count FROM appointments 
        WHERE patient_id = %s AND (COALESCE(rescheduled_date, appointment_date) >= %s)
        AND status IN ('pending', 'confirmed', 'rescheduled')
    ''', (session['id'], today))
    stats['upcoming'] = cursor.fetchone()['count']
    
    return render_template('patient/my_appointments.html', 
                         appointments=appointments, 
                         stats=stats,
                         current_filter=status_filter)

# Cancel appointment (Patient)
@app.route('/patient/cancel-appointment/<int:appointment_id>')
@login_required
@patient_required
def patient_cancel_appointment(appointment_id):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    # Verify appointment belongs to this patient
    cursor.execute('''
        UPDATE appointments SET
        status = 'cancelled',
        updated_at = %s
        WHERE id = %s AND patient_id = %s
    ''', (datetime.now(), appointment_id, session['id']))
    mysql.connection.commit()
    
    flash('Appointment cancelled successfully', 'success')
    return redirect(url_for('my_appointments'))

# Logout route
@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out!', 'info')
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True)