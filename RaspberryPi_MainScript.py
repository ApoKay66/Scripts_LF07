import serial
import time
import mysql.connector
from datetime import datetime, timedelta
import os
import cv2
import face_recognition
from RPLCD.gpio import CharLCD
import RPi.GPIO as GPIO
from picamera2 import Picamera2
import numpy as np

# === CONFIGURATION ===
SERIAL_PORT = '/dev/ttyACM0'
BAUD_RATE = 9600
state = 0

DB_CONFIG = {
    'host': 'localhost',
    'user': 'PiUser',
    'password': '123456',
    'database': 'Sentinel'
}

LCD_PINS = {
    'rs': 25,
    'e': 24,
    'data':[23,17,18,22],  # D4-D7
}
BUZZER_PIN = 26
SERVO_PIN = 19
# === INITIALIZE GPIO ===
GPIO.setmode(GPIO.BCM)          # ✅ Set pin numbering mode FIRST
GPIO.setwarnings(False)

# Setup Buzzer
GPIO.setup(BUZZER_PIN, GPIO.OUT)
GPIO.output(BUZZER_PIN, GPIO.LOW)

# Setup Servo
GPIO.setup(SERVO_PIN, GPIO.OUT)
servo = GPIO.PWM(SERVO_PIN, 50)  # 50Hz PWM (standard)
servo.start(0)                   # Start at 0% duty cycle


# Initialize LCD
lcd = CharLCD(
    numbering_mode=GPIO.BCM,
    cols=16,
    rows=2,
    pin_rs=LCD_PINS['rs'],
    pin_rw=None,
    pin_e=LCD_PINS['e'],
    pins_data=LCD_PINS['data'],
    charmap='A02',
    auto_linebreaks=True
)


# === FUNCTIONS === #

def lcd_display(line1="", line2=""):
    try:
        lcd.clear()
        lcd.write_string(line1[:16])
        if line2:
            lcd.cursor_pos = (1, 0)
            lcd.write_string(line2[:16])
    except Exception as e:
        print(f"LCD ERROR: {e}")


def buzz(duration=0.2):
    GPIO.output(BUZZER_PIN, GPIO.HIGH)
    time.sleep(duration)
    GPIO.output(BUZZER_PIN, GPIO.LOW)
    
def FaceRegocnition():
    global current_person, current_room, state

    # === 1. Load encoding from DB ===
    try:
        cursor.execute("SELECT FaceEncoding FROM Credentials WHERE PersonalNr = %s", (current_person,))
        result = cursor.fetchone()

        if not result or not result[0]:
            print(f"❌ No face encoding found for PersonalNr {current_person}")
            lcd_display("ERR NO ENC", "")
            log_attempt(current_person, current_room, "No Encoding found")
            time.sleep(3)
            state = 0
            return

        known_encoding = np.frombuffer(result[0], dtype=np.float64)

    except Exception as e:
        print(f"❌ DB error fetching encoding: {e}")
        lcd_display("DB ERR FTC","")
        log_attempt(current_person, current_room, "DB error fetching encoding")
        time.sleep(3)
        state = 0
        return

    # === 2. Start camera and perform recognition ===
    try:
        picam2 = Picamera2()
        picam2.configure(picam2.create_preview_configuration(main={"format": 'RGB888', "size": (640, 480)}))
        picam2.start()
        time.sleep(2)

        print("📷 Performing face recognition...")
        lcd_display("Face scanning...", "")

        matched = False
        max_attempts = 20
        for _ in range(max_attempts):
            frame = picam2.capture_array()
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            face_locations = face_recognition.face_locations(rgb_frame)
            face_encodings = face_recognition.face_encodings(rgb_frame, face_locations)

            for encoding in face_encodings:
                match = face_recognition.compare_faces([known_encoding], encoding, tolerance=0.5)[0]
                if match:
                    matched = True
                    break

            if matched:
                break
            time.sleep(0.1)

    except Exception as e:
        print(f"❌ Camera error: {e}")
        lcd_display("ERR CAM", "")
        log_attempt(current_person, current_room, "Kamera Fehlfunktion")
        time.sleep(3)
        state = 0
        return

    finally:
        try:
            picam2.stop()
            picam2.close()
        except Exception:
            pass

    if matched:
        print("✅ Face recognized — access granted")
        lcd_display("Gesicht erkannt","")
        log_attempt(current_person, current_room, "SUCCESS")
        open_door()
        time.sleep(3)
        close_door()
        state = 0
    else:
        print("❌ Face not recognized — access denied")
        lcd_display("Nicht erkannt")
        log_attempt(current_person, current_room, "Gesichtserkennung Fehlgeschlagen")
        time.sleep(3)
        state = 0

def to_time(value):
    if isinstance(value, timedelta):
        return (datetime.min + value).time()
    elif isinstance(value, datetime):
        return value.time()
    elif isinstance(value, str):
        # Handle HH:MM:SS strings
        return datetime.strptime(value, "%H:%M:%S").time()
    return value  # assume it's already datetime.time

# === INITIALIZE SERIAL AND DB ===
try:
    ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=0.1)
except serial.SerialException as e:
    print(f"Serial connection failed: {e}")
    exit(1)

try:
    db = mysql.connector.connect(**DB_CONFIG)
except mysql.connector.Error as e:
    print(f"Database connection failed: {e}")
    exit(1)

cursor = db.cursor()

print("Serial listener started.")

def open_door():
    print("🔓 Opening door...")
    servo.ChangeDutyCycle(7.5)  # ~90 degrees
    time.sleep(1)  # Let servo reach the position
    servo.ChangeDutyCycle(0)   # Stop sending signal to prevent jitter
    time.sleep(2)

def close_door():
    print("🔒 Closing door...")
    servo.ChangeDutyCycle(12)  # ~0 degrees
    time.sleep(1)
    servo.ChangeDutyCycle(0)
    time.sleep(2)

# === STATE VARIABLES ===
current_room = None
current_person = None

# === HELPER: log authentication attempts ===
def log_attempt(person, room, result):
    now = datetime.now()
    log_date = now.date()
    log_time = now.time().replace(microsecond=0)
    cursor.execute(
        "INSERT INTO Logs (PersonalNr, RaumNr, Datum, Uhrzeit, Ergebnis) VALUES (%s, %s, %s, %s, %s)",
        (person, room, log_date, log_time, result)
    )
    db.commit()
    print(f"[LOG] Person {person}, Room {room}, Result: {result}")

# === MAIN LOOP ===
while True:
    if (state == 0):
        lcd_display("Wilkommen!","Karte bitte")
        state = 1

    try:
        
        if ser.in_waiting > 0:
            line = ser.readline().decode('utf-8').strip()
            
            # --- ROOM MESSAGE ---
            if line.startswith("ROOM:"):
                try:
                    current_room = int(line.split(":")[1])
                    print(f"Room set to {current_room}")
                except ValueError:
                    print("ERR")
                    lcd_display("ERR SER","")
                    state = 0

            # --- PERSON MESSAGE ---
            elif line.startswith("PRSNR:"):
                try:
                    current_person = int(line.split(":")[1])
                    print(f"Person set to {current_person}")
                except ValueError:
                    print("ERR")
                    lcd_display("ERR SER")
                    time.sleep(3)
                    state = 0

                # Only check access window if room is already known
                if current_room is not None:
                    now = datetime.now().time()
                    cursor.execute("""
                        SELECT Zugelassen_Ab, Zugelassen_Bis 
                        FROM Raumbenutzer 
                        WHERE RaumNr = %s AND PersonalNr = %s
                        """, (current_room, current_person))
                    result = cursor.fetchone()

                    if result:
                        allowed_from, allowed_until = map(to_time, result)

                        # --- Handle normal and overnight windows ---
                        if allowed_from <= allowed_until:
                            within_range = allowed_from <= now <= allowed_until
                        else:
                            # Time range crosses midnight (e.g., 22:00–02:00)
                            within_range = now >= allowed_from or now <= allowed_until

                        if within_range:
                            print("Access allowed for time window — ACK sent (keypad enabled)")
                            ser.write(b"ACK\n")
                            buzz(0.2)
                            lcd_display("Pin eingeben","")
                        else:
                            print("Access denied (outside time window) — DNY sent")
                            ser.write(b"DNY\n")
                            log_attempt(current_person, current_room, "Außerhalb von Dienstzeit")
                            current_room = None
                            current_person = None
                            lcd_display("Außerhalb","von Dienstzeit")
                            buzz(0.4)
                            time.sleep(0.2)
                            buzz(0.4)
                            time.sleep(3)
                            state=0
                    else:
                        print("No DB entry for room/person — DNY sent")
                        ser.write(b"DNY\n")
                        log_attempt(current_person, current_room, "Keine Berechtigung")
                        lcd_display("Keine","Berechtigung")
                        current_room = None
                        current_person = None
                        buzz(0.4)
                        time.sleep(0.2)
                        buzz(0.4)
                        time.sleep(3)
                        state = 0

            # --- PIN MESSAGE ---
            elif line.startswith("PIN:") and current_person is not None and current_room is not None:
                pin = line.split(":")[1].strip()
                print(f"Received PIN: {pin}")

                cursor.execute("""
                    SELECT COUNT(*) 
                    FROM Credentials 
                    WHERE PersonalNr = %s AND PIN = %s
                """, (current_person, pin))
                result = cursor.fetchone()

                if result and result[0] > 0:
                    print("PIN valid — access granted")
                    ser.write(b"ACK\n")
                    lcd_display("Bitte zur","Kamera")
                    FaceRegocnition()
                else:
                    print("PIN invalid — access denied")
                    ser.write(b"DNY\n")
                    log_attempt(current_person, current_room, "Falscher PIN")
                    lcd_display("Falscher PIN","")
                    time.sleep(3)
                    state = 0

                # Reset after PIN processing
                current_room = None
                current_person = None
    except Exception as e:
        print("Sry Bro, Script went boom :(")
        print(e)
        
    time.sleep(0.3) 

