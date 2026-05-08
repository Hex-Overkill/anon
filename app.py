from flask import Flask, render_template, request, session
from flask_socketio import SocketIO, join_room, leave_room, send, emit
import uuid
import string
import random

app = Flask(__name__)
app.config['SECRET_KEY'] = 'replace-with-a-real-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*")

# In-memory storage (use Redis/DB for production)
rooms = {}        # room_code -> set of session_ids
nicknames = {}    # session_id -> anonymous nickname
room_messages = {} # room_code -> list of messages

def generate_room_code(length=6):
    """Generate a short alphanumeric room code."""
    chars = string.ascii_uppercase + string.digits
    return ''.join(random.choices(chars, k=length))

def generate_anonymous_nick():
    """Generate a random anonymous nickname like 'AnonFox42'."""
    adjectives = ['Silent', 'Shadow', 'Ghost', 'Anon', 'Void', 'Neon', 
                  'Cyber', 'Dark', 'Pulse', 'Echo', 'Zero', 'Nova']
    animals = ['Fox', 'Wolf', 'Raven', 'Owl', 'Hawk', 'Cat', 'Lynx',
               'Shark', 'Panda', 'Koala', 'Badger', 'Moth']
    return f"{random.choice(adjectives)}{random.choice(animals)}{random.randint(10,99)}"

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/room/<room_code>')
def room(room_code):
    if room_code not in rooms:
        return "Room not found", 404
    session['room'] = room_code
    session['nickname'] = generate_anonymous_nick()
    return render_template('room.html', room_code=room_code, nickname=session['nickname'])

@app.route('/create_room')
def create_room():
    code = generate_room_code()
    while code in rooms:  # avoid collision
        code = generate_room_code()
    rooms[code] = set()
    room_messages[code] = []
    return {'room_code': code}

@socketio.on('join')
def on_join(data):
    """Handle user joining a room."""
    room = data.get('room')
    nickname = data.get('nickname', generate_anonymous_nick())
    
    # Track session
    sid = request.sid
    join_room(room)
    
    if room not in rooms:
        rooms[room] = set()
    if room not in room_messages:
        room_messages[room] = []
    
    rooms[room].add(sid)
    nicknames[sid] = nickname
    
    # Send room history to the new user
    for msg in room_messages[room]:
        emit('message', msg, to=sid)
    
    # Notify others
    send(f"{nickname} has joined the room.", to=room)
    # Update user count
    emit('user_count', {'count': len(rooms[room])}, to=room)

@socketio.on('send_message')
def handle_message(data):
    """Handle incoming chat messages."""
    room = data.get('room')
    message = data.get('message', '').strip()
    
    if not message:
        return
    
    sid = request.sid
    nickname = nicknames.get(sid, 'Unknown')
    
    msg_data = {
        'nickname': nickname,
        'message': message,
        'timestamp': __import__('datetime').datetime.now().strftime('%H:%M')
    }
    
    # Store in history (keep last 200 messages)
    if room in room_messages:
        room_messages[room].append(msg_data)
        if len(room_messages[room]) > 200:
            room_messages[room] = room_messages[room][-200:]
    
    emit('message', msg_data, to=room)

@socketio.on('leave')
def on_leave(data):
    """Handle user leaving."""
    room = data.get('room')
    sid = request.sid
    nickname = nicknames.pop(sid, 'Unknown')
    
    leave_room(room)
    if room in rooms:
        rooms[room].discard(sid)
        send(f"{nickname} has left the room.", to=room)
        emit('user_count', {'count': len(rooms[room])}, to=room)

@socketio.on('disconnect')
def on_disconnect():
    """Handle unexpected disconnects."""
    sid = request.sid
    nickname = nicknames.pop(sid, None)
    
    # Find which room(s) the user was in and clean up
    for room_code, members in list(rooms.items()):
        if sid in members:
            members.discard(sid)
            send(f"{nickname or 'A user'} has disconnected.", to=room_code)
            emit('user_count', {'count': len(members)}, to=room_code)

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)