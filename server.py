import socket
import threading
import pickle
import random
import time
import json
import atexit
from typing import Dict, List, Tuple

WORDS = set()
for file in ['words.txt', 'words2.txt']:
    with open(file, 'r', encoding='utf-8') as f:
        WORDS.update(word.strip().lower() for word in f if len(word.strip()) >= 2)

stats: Dict[str, Dict[str, int]] = {}
stats_lock = threading.Lock()

try:
    with open('player_stats.json', 'r', encoding='utf-8') as f:
        loaded_stats = json.load(f)
        with stats_lock:
            for nick, data in loaded_stats.items():
                stats[nick] = {
                    'wins': data.get('wins', 0),
                    'explosions': data.get('explosions', 0),
                    'correct_words': data.get('correct_words', 0),
                    'wrong_words': data.get('wrong_words', 0),
                }
    print(f"Статистика загружена: {len(stats)} игроков")
except FileNotFoundError:
    print("player_stats.json не найден — будет создан новый")
except Exception as e:
    print(f"Ошибка загрузки статистики: {e}")

def save_stats():
    """Сохраняет статистику в файл"""
    try:
        with stats_lock:
            temp_stats = stats.copy()
        with open('player_stats.json', 'w', encoding='utf-8') as f:
            json.dump(temp_stats, f, ensure_ascii=False, indent=4)
        print(f"Статистика сохранена: {len(temp_stats)} игроков")
    except Exception as e:
        print(f"ОШИБКА сохранения статистики: {e}")

atexit.register(save_stats)
def autosave_thread():
    while True:
        time.sleep(30)
        save_stats()

class Client:
    def __init__(self, conn: socket.socket, addr: Tuple[str, int], name: str = None):
        self.conn = conn
        self.addr = addr
        self.name = name
        self.alive = True
        self.room = None

class Room:
    def __init__(self, name: str):
        self.name = name
        self.clients: Dict[str, Client] = {}
        self.game_started = False
        self.current_player = None
        self.current_syllable = None
        self.bomb_timer = 20
        self.timer_offset = 0.0
        self.used_words = set()
        self.player_order: List[str] = []
        self.timer_start = 0.0
        self.game_thread = None

rooms: Dict[str, Room] = {}
rooms_lock = threading.Lock()
clients: Dict[socket.socket, Client] = {}

def generate_syllable() -> str:
    word = random.choice(list(WORDS))
    length = random.randint(2, min(4, len(word)))
    start = random.randint(0, len(word) - length)
    return word[start:start + length].lower()

def validate_word(word: str, syllable: str, used_words: set) -> bool:
    word = word.lower()
    return syllable in word and word in WORDS and word not in used_words

def send_message(client: Client, message: Dict):
    try:
        data = pickle.dumps(message)
        client.conn.sendall(data)
    except Exception:
        disconnect_client(client)

def broadcast_room(room: Room, message: Dict, exclude: Client = None):
    for client in list(room.clients.values()):
        if client != exclude:
            send_message(client, message)

def disconnect_client(client: Client):
    """
    Полное отключение клиента.
    """
    if client.room:
        room = rooms.get(client.room)
        if room and client.name in room.clients:
            del room.clients[client.name]
            if client.name in room.player_order:
                room.player_order.remove(client.name)
            broadcast_room(room, {'type': 'message', 'data': f"{client.name} вышел."})
            if room.game_started and len([c for c in room.clients.values() if c.alive]) < 2:
                announce_winner(room)
                stop_game(room)
            if len(room.clients) == 0:
                with rooms_lock:
                    rooms.pop(client.room, None)
    try:
        client.conn.close()
    except Exception:
        pass
    client.alive = False
    print(f"Клиент {client.name or client.addr} отключён.")

def handle_client(conn: socket.socket, addr: Tuple[str, int]):
    """
    Обработка клиента в отдельном потоке.
    """
    client = Client(conn, addr)
    clients[conn] = client
    try:
        while True:
            data = conn.recv(4096)
            if not data:
                break
            msg = pickle.loads(data)
            handle_message(client, msg)
    except Exception:
        pass
    finally:
        disconnect_client(client)
        clients.pop(conn, None)


def handle_message(client: Client, msg: Dict):
    t = msg['type']

    if t == 'signup':
        name = msg['data']
        if not name or any(c.name == name for r in rooms.values() for c in r.clients.values()):
            send_message(client, {'type': 'error', 'data': 'Имя занято или пустое'})
            return

        client.name = name

        with stats_lock:
            if name not in stats:
                stats[name] = {'wins': 0, 'explosions': 0, 'correct_words': 0, 'wrong_words': 0}

        save_stats()
        send_message(client, {'type': 'success', 'data': 'ok'})

    elif t == 'list_rooms':
        with rooms_lock:
            room_list = [{'name': name, 'players': len(room.clients)} for name, room in rooms.items()]
        send_message(client, {'type': 'rooms', 'data': room_list})



    elif t == 'get_leaderboard':
        with stats_lock:
            leaderboard = sorted(stats.items(), key=lambda x: x[1]['wins'], reverse=True)
            data = [
                {
                    'name': nick,
                    'wins': data['wins'],
                    'explosions': data['explosions'],
                    'correct_words': data['correct_words'],
                    'wrong_words': data['wrong_words']
                }
                for nick, data in leaderboard
            ]
        send_message(client, {'type': 'leaderboard', 'data': data})

    elif t == 'create_room':
        room_name = msg['data']
        with rooms_lock:
            if room_name in rooms:
                send_message(client, {'type': 'error', 'data': 'Комната уже существует'})
                return
            room = Room(room_name)
            room.clients[client.name] = client
            rooms[room_name] = room
        client.room = room_name
        send_message(client, {'type': 'joined', 'data': room_name})

    elif t == 'join_room':
        room_name = msg['data']
        with rooms_lock:
            if room_name not in rooms:
                send_message(client, {'type': 'error', 'data': 'Комната не найдена'})
                return
            room = rooms[room_name]
            if client.name in room.clients:
                return
            room.clients[client.name] = client
        client.room = room_name
        send_message(client, {'type': 'joined', 'data': room_name})
        broadcast_room(room, {'type': 'message', 'data': f"{client.name} зашёл."}, client)

    elif t == 'leave_room':
        if client.room:
            room = rooms[client.room]
            if client.name in room.clients:
                del room.clients[client.name]
                if client.name in room.player_order:
                    room.player_order.remove(client.name)
                broadcast_room(room, {'type': 'message', 'data': f"{client.name} вышел."})
                if room.game_started and len([c for c in room.clients.values() if c.alive]) < 2:
                    announce_winner(room)
                    stop_game(room)
                if len(room.clients) == 0:
                    with rooms_lock:
                        rooms.pop(client.room, None)
            client.room = None
            send_message(client, {'type': 'left_room', 'data': 'ok'})

    elif client.room:
        room = rooms[client.room]

        if t == 'start_game' and not room.game_started:
            start_game(room)

        elif t == 'word' and room.game_started and client.alive and room.current_player == client.name:
            word = msg['data'].strip().lower()
            if validate_word(word, room.current_syllable, room.used_words):
                room.used_words.add(word)
                with stats_lock:
                    stats[client.name]['correct_words'] += 1
                save_stats()

                broadcast_room(room, {'type': 'message', 'data': f"Correct {client.name}: {word} — бомба передана!"})
                next_player(room)
            else:
                with stats_lock:
                    stats[client.name]['wrong_words'] += 1
                save_stats()
                room.timer_offset += 4

                broadcast_room(room,{'type': 'message', 'data': f"Wrong {client.name}: {word} — неверно! Минус 4 секунды."})
                elapsed = time.time() - room.timer_start
                remaining = room.bomb_timer - (elapsed + room.timer_offset)
                broadcast_room(room, {'type': 'timer_update', 'data': max(int(remaining), 0)})
                if remaining <= 0:
                    explode_player(room, "Время вышло после штрафа!")

        elif t == 'close_game':
            disconnect_client(client)

def start_game(room: Room):
    """
    Запуск игры в комнате.
    """
    if len(room.clients) < 2:
        broadcast_room(room, {'type': 'error', 'data': 'Нужно минимум 2 игрока'})
        return
    room.game_started = True
    room.used_words.clear()
    room.player_order = list(room.clients.keys())
    random.shuffle(room.player_order)
    room.current_player = room.player_order[0]
    room.current_syllable = generate_syllable()
    room.timer_offset = 0.0
    room.timer_start = time.time()
    broadcast_room(room, {'type': 'game_start', 'data': {'syllable': room.current_syllable, 'current_player': room.current_player}})
    broadcast_room(room, {'type': 'message', 'data': f"Игра началась!"})

    room.game_thread = threading.Thread(target=bomb_timer_thread, args=(room,))
    room.game_thread.start()

def stop_game(room: Room):
    """
    Остановка игры.
    """
    room.game_started = False
    room.current_player = None
    room.current_syllable = None
    room.timer_offset = 0.0
    room.used_words.clear()
    room.player_order = []
    broadcast_room(room, {'type': 'game_end', 'data': 'Игра завершена'})
    broadcast_room(room, {'type': 'timer_update', 'data': 0})
    for c in room.clients.values():
        c.alive = True

def bomb_timer_thread(room: Room):
    """
    Поток таймера бомбы.
    """
    while room.game_started:
        elapsed = time.time() - room.timer_start
        remaining = room.bomb_timer - (elapsed + room.timer_offset)
        if remaining <= 0:
            explode_player(room, "Время вышло!")
            continue

        broadcast_room(room, {'type': 'timer_update', 'data': int(remaining)})
        time.sleep(1)



def explode_player(room: Room, reason: str):
    if not room.current_player:
        return

    with stats_lock:
        stats[room.current_player]['explosions'] += 1
    save_stats()

    current_client = room.clients.get(room.current_player)
    if current_client:
        current_client.alive = False
        send_message(current_client, {'type': 'you_exploded'})
        room.player_order.remove(room.current_player)

    broadcast_room(room, {'type': 'message', 'data': f"{reason} {room.current_player} — БУМ!"})

    alive_players = [p for p in room.player_order if room.clients[p].alive]

    if len(alive_players) <= 1:
        announce_winner(room)
        stop_game(room)
    else:
        next_player(room)

def announce_winner(room: Room):
    alive = [p for p in room.player_order if room.clients.get(p) and room.clients[p].alive]
    if alive:
        winner = alive[0]
        with stats_lock:
            stats[winner]['wins'] += 1
        save_stats()
        broadcast_room(room, {'type': 'message', 'data': f"Игра окончена! Победитель: {winner} 🔥"})
    else:
        broadcast_room(room, {'type': 'message', 'data': "Игра окончена! Все взорвались..." })


def next_player(room: Room):
    alive = [p for p in room.player_order if room.clients[p].alive]

    if not alive:
        announce_winner(room)
        stop_game(room)
        return

    try:
        idx = alive.index(room.current_player)
    except ValueError:
        idx = -1

    room.current_player = alive[(idx + 1) % len(alive)]
    room.current_syllable = generate_syllable()
    room.timer_offset = 0.0
    room.timer_start = time.time()

    broadcast_room(room, {'type': 'next_turn', 'data': {
        'syllable': room.current_syllable,
        'current_player': room.current_player
    }})

def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('127.0.0.1', 5555))
    server.listen(10)
    print("Сервер запущен на 127.0.0.1:5555")

    threading.Thread(target=autosave_thread, daemon=True).start()

    while True:
        conn, addr = server.accept()
        threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()

if __name__ == "__main__":
    main()