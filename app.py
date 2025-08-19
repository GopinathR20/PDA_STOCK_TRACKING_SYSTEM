from flask import Flask, render_template, request, redirect, session
from db_config import get_connection
from datetime import datetime, timedelta
import random
import string

app = Flask(__name__)
app.secret_key = 'your_secret_key'


def generate_secret_key(length=8):
    chars = string.ascii_letters + string.digits
    return ''.join(random.choice(chars) for _ in range(length))


@app.route('/', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        conn = get_connection()
        cur = conn.cursor()
        cur.execute("SELECT password, privilege FROM users WHERE username = %s", (username,))
        result = cur.fetchone()
        cur.close()
        conn.close()

        if result and result[0] == password:
            session['username'] = username
            session['privilege'] = result[1]
            return redirect('/dashboard')

    return render_template('login.html')


@app.route('/dashboard')
def dashboard():
    if 'username' not in session:
        return redirect('/')

    username = session['username']
    privilege = session['privilege']
    conn = get_connection()
    cur = conn.cursor()

    if privilege == 'admin':
        cur.execute("SELECT username FROM users WHERE privilege != 'admin'")
        users = cur.fetchall()
        user_data = {}

        for user in users:
            uname = user[0]
            try:
                cur.execute(f"SELECT * FROM {uname}")
                user_data[uname] = cur.fetchall()
            except:
                user_data[uname] = []

        cur.close()
        conn.close()
        return render_template('admin.html', data=user_data)

    else:
        try:
            cur.execute(f"SELECT * FROM {username}")
            rows = cur.fetchall()
        except:
            rows = []

        # Helper to determine color status
        def get_status(row):
            in_punch = row[1]
            out_punch = row[2]
            if out_punch:
                return (3, 'white')
            if not in_punch:
                return (3, 'green')
            age = datetime.now() - in_punch
            if age > timedelta(hours=12):
                return (0, 'red')
            elif age > timedelta(hours=6):
                return (1, 'yellow')
            else:
                return (2, 'green')

        sorted_rows = sorted(rows, key=lambda row: get_status(row)[0])
        row_styles = [get_status(row)[1] for row in sorted_rows]

        # Generate shipment numbers
        shipment_numbers = []
        for row in sorted_rows:
            in_punch = row[1]
            if in_punch:
                in_punch_date = in_punch.strftime('%Y-%m-%d')
                shipment_number = f"{in_punch_date}-{username}"
            else:
                shipment_number = "N/A"
            shipment_numbers.append(shipment_number)

        zipped_data = list(zip(sorted_rows, row_styles, shipment_numbers))

        cur.close()
        conn.close()
        return render_template('dashboard.html', data=zipped_data, username=username)


@app.route('/admin/send_package', methods=['GET', 'POST'])
def send_package():
    if 'username' not in session or session['privilege'] != 'admin':
        return redirect('/')

    message = ""
    users = []

    if request.method == 'POST':
        target_user = request.form['target_user']
        in_key = generate_secret_key()
        out_key = generate_secret_key()

        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute(f"""
                INSERT INTO {target_user} (in_secret_key, out_secret_key)
                VALUES (%s, %s)
            """, (in_key, out_key))
            conn.commit()
            message = f"Package sent with In Key: {in_key}, Out Key: {out_key}"
        except Exception as e:
            message = f"Error: {e}"
        finally:
            cur.close()
            conn.close()

    # Fetch users for dropdown
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT username FROM users WHERE privilege != 'admin'")
    users = [row[0] for row in cur.fetchall()]
    cur.close()
    conn.close()

    return render_template('send_package.html', message=message, users=users)


@app.route('/admin/add_user', methods=['GET', 'POST'])
def add_user():
    if 'username' not in session or session['privilege'] != 'admin':
        return redirect('/')

    message = ''
    if request.method == 'POST':
        new_username = request.form['username']
        new_password = request.form['password']

        conn = get_connection()
        cur = conn.cursor()

        cur.execute("SELECT * FROM users WHERE username = %s", (new_username,))
        if cur.fetchone():
            message = 'Username already exists.'
        else:
            try:
                cur.execute(""" 
                    INSERT INTO users (username, password, privilege)
                    VALUES (%s, %s, %s)
                """, (new_username, new_password, 'user'))

                cur.execute(f"""
                    CREATE TABLE {new_username} (
                        package_id SERIAL PRIMARY KEY,
                        in_punch TIMESTAMP,
                        out_punch TIMESTAMP,
                        in_secret_key TEXT,
                        out_secret_key TEXT
                    )
                """)
                conn.commit()
                message = 'User added successfully!'
            except Exception as e:
                conn.rollback()
                message = f'Error: {str(e)}'

        cur.close()
        conn.close()

    return render_template('add_user.html', message=message)


@app.route('/user/verify_key', methods=['GET', 'POST'])
def verify_key():
    if 'username' not in session or session['privilege'] == 'admin':
        return redirect('/')

    username = session['username']
    message = ""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(f"SELECT package_id, in_punch, out_punch FROM {username}")
    packages = cur.fetchall()

    if request.method == 'POST':
        pkg_id = request.form['package_id']
        secret_key = request.form['secret_key']

        cur.execute(f"SELECT in_punch, out_punch, in_secret_key, out_secret_key FROM {username} WHERE package_id = %s", (pkg_id,))
        result = cur.fetchone()

        if result:
            in_punch, out_punch, in_key, out_key = result
            now = datetime.now()

            if not in_punch and secret_key == in_key:
                cur.execute(f"""
                    UPDATE {username}
                    SET in_punch = %s
                    WHERE package_id = %s
                """, (now, pkg_id))
                message = "In punch recorded!"
            elif in_punch and not out_punch and secret_key == out_key:
                cur.execute(f"""
                    UPDATE {username}
                    SET out_punch = %s
                    WHERE package_id = %s
                """, (now, pkg_id))
                message = "Out punch recorded!"
            else:
                message = "Invalid secret key or invalid punch sequence."

            conn.commit()

    cur.execute(f"SELECT package_id, in_punch, out_punch FROM {username}")
    packages = cur.fetchall()
    cur.close()
    conn.close()

    return render_template('verify_key.html', message=message, packages=packages)


@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')


if __name__ == '__main__':
    app.run(debug=True)
