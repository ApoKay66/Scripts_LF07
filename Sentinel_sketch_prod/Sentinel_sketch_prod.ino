#include <SPI.h>
#include <MFRC522.h>
#include <Keypad.h>

#define SS_PIN 10
#define RST_PIN 9

MFRC522 rfid(SS_PIN, RST_PIN);

const byte ROWS = 4;
const byte COLS = 4;
char keys[ROWS][COLS] = {
  {'1','2','3','A'},
  {'4','5','6','B'},
  {'7','8','9','C'},
  {'*','0','#','D'}
};
byte rowPins[ROWS] = {2,3,4,5};
byte colPins[COLS] = {6,7,8,A0};

Keypad keypad = Keypad(makeKeymap(keys), rowPins, colPins, ROWS, COLS);

int RoomNr = 2001;
int currentState = 1;
String keypadInput = "";
bool sentRFID = false;
bool sentPIN = false;


void setup() {
  Serial.begin(9600);
  SPI.begin();
  rfid.PCD_Init();
}

void loop() {
  switch (currentState) {
    case 1:
      handleRFID();
      break;
    case 2:
      handleCardResponse();
      break;
    case 3:
      handleKeypadInput();
      break;
    case 4:
      handlePinResponse();
      break;
  }
}

void handleRFID() {
  // Wenn Karte vorhanden -> lese UID und sende an Pi
  if (!rfid.PICC_IsNewCardPresent()) return;
  if (!rfid.PICC_ReadCardSerial()) return;

  // UID auslesen
  String uid = "";
  for (byte i = 0; i < rfid.uid.size; i++) {
    if (rfid.uid.uidByte[i] < 0x10) uid += "0";
    uid += String(rfid.uid.uidByte[i], HEX);
  }

  // Personalnummer aus Block 4 lesen
  long personalnummer = readIntegerFromBlock(4);

  if (personalnummer != -1) {
    Serial.print("ROOM:");
    Serial.println(RoomNr);
    Serial.print("PRSNR:");
    Serial.println(personalnummer);
  } else {
    return;
  }

  // Wir erwarten eine Antwort vom Pi (z.B. ACCESS:GRANTED oder CARD:PIN_REQUIRED)
  currentState = 2;

  rfid.PICC_HaltA(); // Stop reading this card until removed/added
  rfid.PCD_Init(); // Re-init if stuck
}

void handleCardResponse() {
  if (Serial.available()) {
    String response = Serial.readStringUntil('\n');
    response.trim();

    if (response == "ACK") {
      currentState = 3;
    } else if (response == "DNY") {
      currentState = 1;
    } else {
      Serial.print("Unexpected response: ");
      Serial.println(response);
    }
  }
}

void handleKeypadInput() {
  char key = keypad.getKey();
  if (key) {
    if (key == '#') {
      if (keypadInput.length() > 0) {
        Serial.print("PIN:");
        Serial.println(keypadInput);
        sentPIN = true;
        keypadInput = "";
        currentState = 4;
      }
    } else if (key == '*') {
      keypadInput = "";
    } else {
      keypadInput += key;
    }
  }
}

void handlePinResponse() {
  if (Serial.available()) {
    String response = Serial.readStringUntil('\n');
    response.trim();

    if (response == "ACK") {
    } else if (response == "DNY") {
    } else {
      Serial.print("Unexpected response: ");
      Serial.println(response);
    }

    // Reset state
    currentState = 1;
  }
}

bool authenticateBlock(byte blockAddr) {
  MFRC522::MIFARE_Key key;
  for (byte i = 0; i < 6; i++) key.keyByte[i] = 0xFF;
  MFRC522::StatusCode status = rfid.PCD_Authenticate(
      MFRC522::PICC_CMD_MF_AUTH_KEY_A, blockAddr, &key, &(rfid.uid));
  return (status == MFRC522::STATUS_OK);
}

// Lese 16 Byte aus einem Block
bool readBlock(byte blockAddr, byte* buffer) {
  if (!authenticateBlock(blockAddr)) return false;
  byte size = 18; // muss 18 sein laut Library
  MFRC522::StatusCode status = rfid.MIFARE_Read(blockAddr, buffer, &size);
  return (status == MFRC522::STATUS_OK);
}

// Lese Integer (4 Byte) aus Block
long readIntegerFromBlock(byte blockAddr) {
  byte data[18];
  if (!readBlock(blockAddr, data)) {
    return -1;
  }
  long value =  ((long)data[0] << 24) |
                ((long)data[1] << 16) |
                ((long)data[2] << 8) |
                ((long)data[3]);
  return value;
}
