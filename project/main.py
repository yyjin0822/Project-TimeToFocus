import sys, subprocess, os, time
from datetime import datetime
from PyQt5.QtWidgets import QApplication, QMainWindow, QListWidgetItem, QTableWidgetItem
from PyQt5.QtGui import QPixmap, QImage, QIcon
from PyQt5.QtCore import pyqtSlot, Qt, QTimer, QDate

GUI_FILE_NAME = 'gui'
subprocess.run([
    sys.executable,
    '-m', 'PyQt5.uic.pyuic',
    '-x', f'{GUI_FILE_NAME}.ui',
    '-o', f'{GUI_FILE_NAME}.py'
])
from gui import Ui_MainWindow
from Thread import CameraThread
from detector import ManualDetector, StateJudge, NORMAL, DROWSY, POSTURE, AWAY


RECORD_FILE = 'record.txt'  # 공부 기록: 한 줄에 한 번씩
MINUTE = 1  # 1분 = 60초 (시연할 때는 1로 바꾸면 1분이 1초가 된다)
COLORS = {NORMAL: '#c8e6c9', DROWSY: '#ffcdd2', POSTURE: '#ffe0b2', AWAY: '#e0e0e0', 
          '쉬는시간': '#bbdefb', '일시정지': '#fff9c4', '정지': '#ffffff'}
ALERTS = {DROWSY: '<졸음 감지!>\n집중할 시간이야!', POSTURE: '<자세 불량!>\n집중할 시간이야!', AWAY: '<자리 비움!>\n집중할 시간이야!'}


def fmt(sec):
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


class Form(QMainWindow, Ui_MainWindow):
    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.dateEdit.setDate(QDate.currentDate())

        self.detector = ManualDetector()
        self.judge = StateJudge()
        self.last_image = None
        self.last_tick = 0.0
        self.total_sec = 0.0   # 총 공부 시간: 시작 ~ 정지 (쉬는시간, 일시정지 제외)
        self.focus_sec = 0.0   # 집중 시간
        self.study_sec = 0.0   # 마지막 쉬는시간 이후 공부한 시간
        self.break_left = 0.0  # 남은 쉬는시간
        self.paused = False

        self.start_time = None
        self.counts = {DROWSY: 0, POSTURE: 0, AWAY: 0}

        # 화면 안내
        self.mini = False
        self.screen_state = None
        self.lblScreen.hide()
        self.frmCam.setStyleSheet("background-color: black;")

        self.tableHistory.verticalHeader().setDefaultAlignment(Qt.AlignCenter)

        self.btnMini.clicked.connect(self.toggle_mini)
        self.btnSearch.clicked.connect(self.load_stats)
        self.btnStart.clicked.connect(self.start_study)
        self.btnBreak.clicked.connect(self.toggle_pause)
        self.btnStop.clicked.connect(self.stop_study)
        self.btnNormal.clicked.connect(lambda: self.set_state(NORMAL))
        self.btnDrowsy.clicked.connect(lambda: self.set_state(DROWSY))
        self.btnPosture.clicked.connect(lambda: self.set_state(POSTURE))
        self.btnAway.clicked.connect(lambda: self.set_state(AWAY))

        # 상태 확인 0.2초 마다
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

        self.camera_thread = CameraThread(self)
        self.camera_thread.send_image.connect(self.handle_data)
        self.camera_thread.start()

    @pyqtSlot(QImage)
    def handle_data(self, image):
        self.last_image = image
        self.lblImg.setPixmap(QPixmap.fromImage(image).scaled(self.lblImg.size(), Qt.KeepAspectRatio))

    def set_state(self, state):
        self.detector.state = state

    def start_study(self):
        if self.start_time is not None:
            return
        self.start_time = datetime.now()
        self.counts = {DROWSY: 0, POSTURE: 0, AWAY: 0}
        self.btnNormal.setChecked(True)
        self.set_state(NORMAL)
        self.total_sec = 0.0
        self.focus_sec = 0.0
        self.study_sec = 0.0
        self.judge.reset()
        self.last_tick = time.monotonic()
        self.timer.start(200)

    def stop_study(self):
        if self.start_time is None:
            return
        self.timer.stop()
        self.save_record()
        self.start_time = None
        self.break_left = 0.0
        self.paused = False
        self.btnBreak.setText("일시정지")
        self.show_state("정지")

    def toggle_pause(self):
        if self.start_time is None:
            return
        self.tick()
        self.paused = not self.paused
        self.btnBreak.setText("계속하기" if self.paused else "일시정지")
        self.judge.reset()
        self.tick()

    def show_state(self, state, extra=""):
        self.lblState.setText(state + extra)
        self.lblState.setStyleSheet(f"background-color: {COLORS[state]};")
        if state != self.screen_state:
            self.screen_state = None
            self.lblScreen.hide()

    def show_screen(self, state, text):
        self.screen_state = state
        self.lblScreen.setText(text)
        color = "30, 90, 200" if state == "쉬는시간" else "200, 0, 0"
        self.lblScreen.setStyleSheet(f"background-color: rgba({color}, 220); color: white;"
                                     "font-size: 44pt; font-weight: bold; font-family: '맑은 고딕';")
        self.lblScreen.show()

    def toggle_mini(self):
        self.mini = not self.mini
        if self.mini:
            self.lblImg.setFixedSize(320, 240)
            self.lblImg.move(160, 120)  # 640x480 상자의 가운데
            self.btnMini.setText("크게 보기")
        else:
            self.lblImg.setFixedSize(640, 480)
            self.lblImg.move(0, 0)
            self.btnMini.setText("작게 보기")

    def save_record(self):
        # 예: 2026-12-30 14:20,3600,2900,2,1,0
        with open(RECORD_FILE, "a", encoding="utf-8") as f:
            f.write(f"{self.start_time:%Y-%m-%d %H:%M},"
                    f"{int(self.total_sec)},{int(self.focus_sec)},"
                    f"{self.counts[DROWSY]},{self.counts[POSTURE]},{self.counts[AWAY]}\n")

    def load_stats(self):
        date = self.dateEdit.date().toString("yyyy-MM-dd")
        focus_sum, drowsy_sum, posture_sum, away_sum = 0, 0, 0, 0
        total_sum = 0

        self.tableHistory.setRowCount(0)
        if os.path.exists(RECORD_FILE):
            with open(RECORD_FILE, encoding="utf-8") as f:
                for line in f:
                    if not line.startswith(date):
                        continue
                    start, total, focus, drowsy, posture, away = line.strip().split(",")
                    values = [start[11:], fmt(int(total)), fmt(int(focus)), drowsy, posture, away]
                    row = self.tableHistory.rowCount()
                    self.tableHistory.insertRow(row)
                    for col, v in enumerate(values):
                        item = QTableWidgetItem(v)
                        item.setTextAlignment(Qt.AlignCenter)
                        self.tableHistory.setItem(row, col, item)
                    focus_sum += int(focus)
                    total_sum += int(total)
                    drowsy_sum += int(drowsy)
                    posture_sum += int(posture)
                    away_sum += int(away)

        rate = focus_sum * 100 // total_sum if total_sum else 0
        self.lblTotalFocus.setText(f"집중 {fmt(focus_sum)} ({rate}%)")
        self.lblDrowsyCnt.setText(f"졸음 {drowsy_sum}회")
        self.lblPostureCnt.setText(f"자세불량 {posture_sum}회")
        self.lblAwayCnt.setText(f"자리비움 {away_sum}회")

        self.listCapture.clear()
        if os.path.exists("Pictures"):
            for name in sorted(os.listdir("Pictures")):
                parts = name[:-4].split("_")
                if len(parts) == 3 and parts[0] == date.replace("-", ""):
                    t, state = parts[1], parts[2]
                    icon = QIcon(f"Pictures/{name}")
                    self.listCapture.addItem(QListWidgetItem(icon, f"{t[:2]}:{t[2:4]} {state}"))

    def tick(self):
        now = time.monotonic()
        dt = now - self.last_tick
        self.last_tick = now

        if self.paused:
            self.show_state("일시정지")
            return

        if self.break_left > 0:
            self.break_left -= dt
            left = max(0, int(self.break_left))
            left_text = f"{left // 60:02d}:{left % 60:02d}"
            self.show_state("쉬는시간", " " + left_text)
            self.show_screen("쉬는시간", f"쉬는시간\n{left_text}")
            if self.break_left <= 0:
                QApplication.beep()
                self.study_sec = 0.0
                self.judge.reset()
            return

        self.total_sec += dt
        self.lblTime.setText(fmt(int(self.total_sec)))
        self.study_sec += dt
        state = self.detector.detect(self.last_image)
        if state == NORMAL:
            self.focus_sec += dt
        self.show_state(state)
        alert = self.judge.update(state)
        if alert:
            self.show_alert(alert)
        if self.study_sec >= self.spinStudy.value() * MINUTE:
            QApplication.beep()
            self.break_left = self.spinBreak.value() * MINUTE

    def show_alert(self, alert):
        QApplication.beep()
        self.show_screen(alert, ALERTS[alert])
        now = datetime.now()
        self.listLog.insertItem(0, f"{now:%H:%M:%S} {alert}")
        self.counts[alert] += 1
        self.save_capture(now, alert)

    def save_capture(self, now, alert):
        if self.last_image is None:
            return
        os.makedirs("Pictures", exist_ok=True)
        path = f"Pictures/{now:%Y%m%d_%H%M%S}_{alert}.jpg"
        if not self.last_image.save(path):
            print("Warning: 사진을 저장하지 못했습니다.")
            return
        pixmap = QPixmap.fromImage(self.last_image)
        self.lblCapture.setPixmap(pixmap)
        icon = QIcon(pixmap)
        self.listCapture.insertItem(0, QListWidgetItem(icon, f"{now:%H:%M} {alert}"))

    def closeEvent(self, event):
        # 윈도우가 닫힐 때 스레드를 안전하게 종료시킵니다.
        print("X 버튼 클릭: 앱 종료 중...")
        self.stop_study()
        self.camera_thread.stop()
        event.accept()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    w = Form()
    w.show()
    sys.exit(app.exec())
