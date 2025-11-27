import sys
import socket
import pickle
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QLineEdit, QPushButton, QTextEdit, QTableWidget, \
    QTableWidgetItem, QHeaderView, QHBoxLayout
from PyQt6.QtCore import QThread, pyqtSignal, Qt


class NetworkThread(QThread):
    """
    Поток для сетевого взаимодействия.
    """
    message_received = pyqtSignal(dict)

    def __init__(self, host, port):
        super().__init__()
        self.host = host
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.connected = False

    def run(self):
        try:
            self.sock.connect((self.host, self.port))
            self.connected = True
            while self.connected:
                data = self.sock.recv(4096)
                if not data:
                    break
                msg = pickle.loads(data)
                self.message_received.emit(msg)
        except Exception as e:
            print(f"Ошибка сети: {e}")
        finally:
            self.connected = False

    def send(self, msg: dict):
        if self.connected:
            data = pickle.dumps(msg)
            self.sock.sendall(data)

class LobbyWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Word Bomb - Лобби")
        self.setMinimumSize(1000, 600)

        main_layout = QHBoxLayout()

        # комнаты
        left_layout = QVBoxLayout()

        self.name_label = QLabel("Имя:")
        self.name_edit = QLineEdit()
        self.connect_btn = QPushButton("Подключиться")
        self.connect_btn.clicked.connect(self.signup)

        self.rooms_label = QLabel("Комнаты:")
        self.rooms_table = QTableWidget(0, 2)
        self.rooms_table.setHorizontalHeaderLabels(["Название", "Игроки"])
        self.rooms_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.rooms_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)

        self.refresh_rooms_btn = QPushButton("Обновить комнаты")
        self.refresh_rooms_btn.clicked.connect(self.list_rooms)

        self.create_room_label = QLabel("Создать комнату:")
        self.create_room_edit = QLineEdit()
        self.create_room_btn = QPushButton("Создать")
        self.create_room_btn.clicked.connect(self.create_room)

        self.join_room_btn = QPushButton("Присоединиться")
        self.join_room_btn.clicked.connect(self.join_room)

        left_layout.addWidget(self.name_label)
        left_layout.addWidget(self.name_edit)
        left_layout.addWidget(self.connect_btn)
        left_layout.addWidget(self.rooms_label)
        left_layout.addWidget(self.rooms_table)
        left_layout.addWidget(self.refresh_rooms_btn)
        left_layout.addWidget(self.create_room_label)
        left_layout.addWidget(self.create_room_edit)
        left_layout.addWidget(self.create_room_btn)
        left_layout.addWidget(self.join_room_btn)

        # лидерборд
        right_layout = QVBoxLayout()

        leaderboard_label = QLabel("Лидерборд")
        leaderboard_label.setStyleSheet("font-size: 16px; font-weight: bold;")

        self.leaderboard_table = QTableWidget(0, 5)
        self.leaderboard_table.setHorizontalHeaderLabels([
            "Ник", "Победы", "Взрывы", "Правильные", "Неправильные"
        ])
        self.leaderboard_table.setSortingEnabled(True)
        self.leaderboard_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.leaderboard_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self.refresh_leaderboard_btn = QPushButton("Обновить лидерборд")
        self.refresh_leaderboard_btn.clicked.connect(self.get_leaderboard)

        right_layout.addWidget(leaderboard_label)
        right_layout.addWidget(self.leaderboard_table)
        right_layout.addWidget(self.refresh_leaderboard_btn)
        right_layout.addStretch()

        main_layout.addLayout(left_layout, stretch=1)
        main_layout.addLayout(right_layout, stretch=1)

        self.setLayout(main_layout)

        self.net_thread = NetworkThread('127.0.0.1', 5555)
        self.net_thread.message_received.connect(self.handle_message)
        self.net_thread.start()

        self.game_window = None

    def signup(self):
        name = self.name_edit.text().strip()
        if name:
            self.net_thread.send({'type': 'signup', 'data': name})
            self.name_edit.setEnabled(False)
            self.connect_btn.setEnabled(False)

    def list_rooms(self):
        self.net_thread.send({'type': 'list_rooms'})

    def get_leaderboard(self):
        self.net_thread.send({'type': 'get_leaderboard'})

    def create_room(self):
        room_name = self.create_room_edit.text().strip()
        if room_name:
            self.net_thread.send({'type': 'create_room', 'data': room_name})

    def join_room(self):
        selected = self.rooms_table.selectedIndexes()
        if selected:
            row = selected[0].row()
            room_name = self.rooms_table.item(row, 0).text()
            self.net_thread.send({'type': 'join_room', 'data': room_name})

    def handle_message(self, msg: dict):
        msg_type = msg['type']
        if msg_type == 'success':
            self.get_leaderboard()
            self.list_rooms()
        elif msg_type == 'error':
            print(f"Ошибка: {msg['data']}")
        elif msg_type == 'rooms':
            self.rooms_table.setRowCount(0)
            for room in msg['data']:
                row = self.rooms_table.rowCount()
                self.rooms_table.insertRow(row)
                self.rooms_table.setItem(row, 0, QTableWidgetItem(room['name']))
                self.rooms_table.setItem(row, 1, QTableWidgetItem(str(room['players'])))
        elif msg_type == 'leaderboard':
            self.leaderboard_table.setSortingEnabled(False)
            self.leaderboard_table.setRowCount(0)

            for entry in msg['data']:
                row = self.leaderboard_table.rowCount()
                self.leaderboard_table.insertRow(row)
                self.leaderboard_table.setItem(row, 0, QTableWidgetItem(entry['name']))
                self.leaderboard_table.setItem(row, 1, QTableWidgetItem(str(entry['wins'])))
                self.leaderboard_table.setItem(row, 2, QTableWidgetItem(str(entry['explosions'])))
                self.leaderboard_table.setItem(row, 3, QTableWidgetItem(str(entry['correct_words'])))
                self.leaderboard_table.setItem(row, 4, QTableWidgetItem(str(entry['wrong_words'])))

            self.leaderboard_table.setSortingEnabled(True)
            self.leaderboard_table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        elif msg_type == 'joined':
            self.net_thread.message_received.disconnect(self.handle_message)
            self.hide()
            self.game_window = GameWindow(self, self.net_thread, self.name_edit.text())
            self.game_window.show()

class GameWindow(QWidget):
    """
    Окно игры.
    """
    def __init__(self, lobby_window: LobbyWindow, net_thread: NetworkThread, player_name: str):
        super().__init__()
        self.lobby_window = lobby_window
        self.setWindowTitle("Word Bomb - Игра")
        self.layout = QVBoxLayout()

        self.chat = QTextEdit()
        self.chat.setReadOnly(True)

        self.timer_label = QLabel("Осталось: -- сек")
        self.timer_label.setStyleSheet("font-weight: bold; color: red;")

        self.word_edit = QLineEdit()
        self.send_word_btn = QPushButton("Отправить слово")
        self.send_word_btn.clicked.connect(self.send_word)
        self.word_edit.returnPressed.connect(self.send_word)
        self.send_word_btn.setEnabled(False)
        self.word_edit.setEnabled(False)

        self.start_game_btn = QPushButton("Старт игры")
        self.start_game_btn.clicked.connect(self.start_game)
        self.exit_btn = QPushButton("Выход")
        self.exit_btn.clicked.connect(self.initiate_leave)

        self.layout.addWidget(self.chat)
        self.layout.addWidget(self.timer_label)
        self.layout.addWidget(self.word_edit)
        self.layout.addWidget(self.send_word_btn)
        self.layout.addWidget(self.start_game_btn)
        self.layout.addWidget(self.exit_btn)

        self.setLayout(self.layout)

        self.net_thread = net_thread
        self.player_name = player_name
        self.net_thread.message_received.connect(self.handle_message)
        self.alive = True

    def start_game(self):
        self.net_thread.send({'type': 'start_game'})

    def send_word(self):
        word = self.word_edit.text().strip()
        if word:
            self.net_thread.send({'type': 'word', 'data': word})
            self.word_edit.clear()

    def initiate_leave(self):
        self.net_thread.send({'type': 'leave_room'})
        self.close()

    def complete_leave(self):
        self.net_thread.message_received.disconnect(self.handle_message)
        self.net_thread.message_received.connect(self.lobby_window.handle_message)
        self.lobby_window.get_leaderboard()
        self.close()
        self.lobby_window.show()

    def handle_message(self, msg: dict):
        msg_type = msg['type']
        if msg_type == 'message':
            self.chat.append(msg['data'])
        elif msg_type in ['game_start', 'next_turn']:
            syllable = msg['data']['syllable']
            player = msg['data']['current_player']
            self.chat.append(f"Слог: {syllable.upper()}. Ход: {player}")
            is_my_turn = (player == self.player_name)
            self.send_word_btn.setEnabled(self.alive and is_my_turn)
            self.word_edit.setEnabled(self.alive and is_my_turn)
            if is_my_turn:
                self.chat.append("Ваш ход!")
        elif msg_type == 'timer_update':
            remaining = msg['data']
            self.timer_label.setText(f"Осталось: {remaining} сек" if remaining > 0 else "Время вышло!")
        elif msg_type == 'game_end':
            self.chat.append(msg['data'])
            self.send_word_btn.setEnabled(False)
            self.word_edit.setEnabled(False)
            self.start_game_btn.setEnabled(True)
            self.timer_label.setText("Осталось: -- сек")
            self.alive = True
        elif msg_type == 'you_exploded':
            self.alive = False
            self.send_word_btn.setEnabled(False)
            self.word_edit.setEnabled(False)
        elif msg_type == 'error':
            self.chat.append(f"Ошибка: {msg['data']}")
        elif msg_type == 'success':
            self.chat.append(msg['data'])
        elif msg_type == 'left_room':
            self.complete_leave()

    def closeEvent(self, event):
        self.initiate_leave()
        event.ignore()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = LobbyWindow()
    window.show()
    sys.exit(app.exec())