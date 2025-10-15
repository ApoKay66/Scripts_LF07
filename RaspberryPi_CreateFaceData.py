import time
import cv2
import numpy as np
import mysql.connector
from picamera2 import Picamera2
import face_recognition

# === CONFIG ===
DB_CONFIG = {
    'host': 'localhost',
    'user': 'PiUser',
    'password': '123456',
    'database': 'Sentinel'
}

def validate_face(image):
    """Ensure exactly one face is in the image."""
    rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    face_encodings = face_recognition.face_encodings(rgb_image)
    if len(face_encodings) == 1:
        return face_encodings[0]
    elif len(face_encodings) == 0:
        print("❌ No face detected. Try again.")
    else:
        print("❌ Multiple faces detected. Please ensure only one person is in front of the camera.")
    return None

def update_face_encoding(personal_nr, encoding):
    try:
        db = mysql.connector.connect(**DB_CONFIG)
        cursor = db.cursor()

        # Check if the user exists in the Credentials table
        cursor.execute("SELECT COUNT(*) FROM Credentials WHERE PersonalNr = %s", (personal_nr,))
        count = cursor.fetchone()[0]

        if count == 0:
            print(f"❌ No entry found in Credentials table for PersonalNr {personal_nr}. Please create it first.")
            return

        # Update the encoding
        encoding_blob = encoding.tobytes()
        cursor.execute("""
            UPDATE Credentials
            SET FaceEncoding = %s
            WHERE PersonalNr = %s
        """, (encoding_blob, personal_nr))

        db.commit()
        print(f"✅ Face encoding updated in database for PersonalNr {personal_nr}.")

    except mysql.connector.Error as err:
        print(f"❌ Database error: {err}")
    finally:
        db.close()

def capture_and_register_face(personal_nr):
    picam2 = Picamera2()
    picam2.configure(picam2.create_preview_configuration(main={"format": 'RGB888', "size": (640, 480)}))
    picam2.start()
    time.sleep(2)  # Allow camera to warm up

    print("\n📸 Ready to capture. Press 's' to take a photo. Press 'q' to quit.\n")

    while True:
        frame = picam2.capture_array()
        cv2.imshow("Camera Preview - Press 's' to capture, 'q' to quit", frame)
        key = cv2.waitKey(1)

        if key == ord('s'):
            print("🧠 Validating face...")
            encoding = validate_face(frame)
            if encoding is not None:
                update_face_encoding(personal_nr, encoding)
                break
            else:
                print("🔁 Please try again.")
        elif key == ord('q'):
            print("👋 Exiting without saving.")
            break

    picam2.stop()
    picam2.close()
    cv2.destroyAllWindows()

# === MAIN ===
if __name__ == "__main__":
    personal_nr = input("Enter PersonalNr: ").strip()
    if not personal_nr.isdigit():
        print("❌ Invalid PersonalNr. Must be numeric.")
    else:
        capture_and_register_face(int(personal_nr))
