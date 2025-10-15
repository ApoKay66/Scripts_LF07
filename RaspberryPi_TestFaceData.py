import time
import cv2
import numpy as np
import mysql.connector
import face_recognition
from picamera2 import Picamera2

# === CONFIG ===
DB_CONFIG = {
    'host': 'localhost',
    'user': 'PiUser',
    'password': '123456',
    'database': 'Sentinel'
}

def load_all_known_faces():
    known_encodings = []
    known_ids = []
    try:
        db = mysql.connector.connect(**DB_CONFIG)
        cursor = db.cursor()
        cursor.execute("SELECT PersonalNr, FaceEncoding FROM Credentials WHERE FaceEncoding IS NOT NULL")
        for personal_nr, encoding_blob in cursor.fetchall():
            encoding = np.frombuffer(encoding_blob, dtype=np.float64)
            if encoding.shape == (128,):
                known_encodings.append(encoding)
                known_ids.append(str(personal_nr))
            else:
                print(f"⚠️ Invalid encoding shape for ID {personal_nr}, skipping: {encoding.shape}")
    except mysql.connector.Error as err:
        print(f"❌ Database error: {err}")
    finally:
        db.close()
    print(f"✅ Loaded {len(known_encodings)} known face(s) from database.")
    return known_encodings, known_ids

def recognize_faces_live(known_encodings, known_ids):
    picam2 = Picamera2()
    # Use preview configuration so camera is in streaming mode
    config = picam2.create_preview_configuration(main={"format": 'RGB888', "size": (640, 480)})
    picam2.configure(config)
    picam2.start()
    time.sleep(2)  # let camera warm up

    print("\n📡 Starting multi-face recognition. Press 'q' to quit.\n")

    while True:
        frame = picam2.capture_array()
        # Debug print
        print("Captured frame shape:", frame.shape, "dtype:", frame.dtype)

        # If there are 4 channels (RGBA, etc.), drop the last channel
        if frame.ndim == 3 and frame.shape[2] == 4:
            frame = frame[:, :, :3]

        # If still not 3 channels, skip this frame
        if frame.ndim != 3 or frame.shape[2] != 3:
            print("⚠️ Unexpected frame shape, skipping this frame.")
            continue

        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        face_locations = face_recognition.face_locations(rgb_frame)
        face_encodings = face_recognition.face_encodings(rgb_frame, face_locations)

        for face_encoding, face_location in zip(face_encodings, face_locations):
            matches = face_recognition.compare_faces(known_encodings, face_encoding, tolerance=0.5)
            label = "Unknown"
            color = (0, 0, 255)
            if True in matches:
                match_index = matches.index(True)
                label = f"ID {known_ids[match_index]}"
                color = (0, 255, 0)
            top, right, bottom, left = face_location
            cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
            cv2.rectangle(frame, (left, bottom - 20), (right, bottom), color, cv2.FILLED)
            cv2.putText(frame, label, (left + 6, bottom - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)

        cv2.imshow("Live Face Recognition", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            print("👋 Exiting recognition.")
            break

    picam2.stop()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    known_encodings, known_ids = load_all_known_faces()
    if known_encodings:
        recognize_faces_live(known_encodings, known_ids)
    else:
        print("❌ No valid encodings loaded. Aborting.")
