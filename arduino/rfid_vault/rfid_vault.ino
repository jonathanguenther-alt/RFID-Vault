/*
  RFID Vault – Arduino part (Uno R3, RC522, 16x2 LCD)

  What it does:
    - Reads block 4 of a MIFARE Classic card and compares it with ACCESS_KEY.
    - Shows the result on the LCD and sends it to the PC over serial (9600 baud):
        "READY"           after start-up
        "ACCESS_GRANTED"  card matches ACCESS_KEY
        "ACCESS_DENIED"   wrong card or read error
    - The PC script (software/rfid_vault.py) sends status lines back:
        "OPEN"       -> LCD line 2: "Vault: open"
        "LOCKED"     -> LCD line 2: "Vault: locked"
        "PC:<text>"  -> show <text> (max. 16 characters) on LCD line 2

  Write your key to a card first with arduino/rfid_write_key/rfid_write_key.ino
  (use the SAME ACCESS_KEY in both sketches).

  RC522 (3.3 V ONLY!):
    SDA -> 10, SCK -> 13, MOSI -> 11, MISO -> 12, RST -> 9, 3.3V, GND

  16x2 LCD (LCD pin -> Arduino):
    1  VSS -> GND
    2  VDD -> 5V
    3  V0  -> potentiometer wiper (outer pins: 5V and GND)
    4  RS  -> 7
    5  RW  -> GND
    6  E   -> 8
    11 D4  -> 4
    12 D5  -> 3
    13 D6  -> 2
    14 D7  -> A0
    15 A   -> 5V via 220 ohm
    16 K   -> GND

  Libraries: MFRC522 (by miguelbalboa, Library Manager), LiquidCrystal (bundled with the IDE)
*/

#include <SPI.h>
#include <MFRC522.h>
#include <LiquidCrystal.h>

// ============================================================================
// TODO: CHANGE THIS KEY!
// Up to 16 characters. It must match the text written to your card with
// rfid_write_key.ino. "ExampleKey" is only a placeholder.
// ============================================================================
const char ACCESS_KEY[17] = "ExampleKey";

#define SS_PIN  10
#define RST_PIN 9

MFRC522 rfid(SS_PIN, RST_PIN);
MFRC522::MIFARE_Key key;
LiquidCrystal lcd(7, 8, 4, 3, 2, A0);  // RS, E, D4, D5, D6, D7

const byte DATA_BLOCK    = 4;
const byte TRAILER_BLOCK = 7;
const unsigned int RESULT_MS = 2000;   // how long the result stays on the LCD

// Last status reported by the PC: 0 = unknown (no PC), 1 = open, 2 = locked
byte vaultStatus = 0;

// Receive buffer for lines from the PC
char rxBuffer[24];
byte rxLength = 0;

void setup() {
  Serial.begin(9600);
  SPI.begin();
  rfid.PCD_Init();
  lcd.begin(16, 2);

  for (byte i = 0; i < 6; i++) key.keyByte[i] = 0xFF;  // factory default key A

  showReady();
  Serial.println(F("READY"));
}

void loop() {
  checkSerial(true);

  if (!rfid.PICC_IsNewCardPresent()) return;
  if (!rfid.PICC_ReadCardSerial())   return;

  byte data[16];
  bool ok      = readBlock(data);
  bool granted = ok && ACCESS_KEY[0] != '\0' && memcmp(data, ACCESS_KEY, 16) == 0;

  showResult(granted, ok, data);

  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();

  // Keep listening to the PC while the result is shown (no blocking delay)
  unsigned long start = millis();
  while (millis() - start < RESULT_MS) {
    checkSerial(false);
  }
  showReady();
}

// ---------------- Display ----------------

void showReady() {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(F("Hold card near"));
  showStatus();
}

void showStatus() {
  lcd.setCursor(0, 1);
  if (vaultStatus == 1)      lcd.print(F("Vault: open     "));
  else if (vaultStatus == 2) lcd.print(F("Vault: locked   "));
  else                       lcd.print(F("                "));
}

void showResult(bool granted, bool ok, const byte *data) {
  lcd.clear();
  lcd.setCursor(0, 0);
  if (granted) {
    lcd.print(F("Access granted"));
    Serial.println(F("ACCESS_GRANTED"));
  } else {
    lcd.print(F("Access denied"));
    Serial.println(F("ACCESS_DENIED"));
  }

  lcd.setCursor(0, 1);
  if (ok) {
    char text[17];
    for (byte i = 0; i < 16; i++) {
      text[i] = (data[i] >= 32 && data[i] <= 126) ? data[i] : ' ';
    }
    text[16] = '\0';
    lcd.print(text);
  } else {
    lcd.print(F("Read error"));
  }
}

// ---------------- Serial commands from the PC ----------------

// Reads characters without blocking and handles complete lines.
// updateLcd = false: only remember the status, leave the result on the LCD.
void checkSerial(bool updateLcd) {
  while (Serial.available() > 0) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      rxBuffer[rxLength] = '\0';
      handleCommand(rxBuffer, updateLcd);
      rxLength = 0;
    } else if (rxLength < sizeof(rxBuffer) - 1) {
      rxBuffer[rxLength++] = c;
    }
  }
}

void handleCommand(const char *cmd, bool updateLcd) {
  if (strcmp(cmd, "OPEN") == 0) {
    vaultStatus = 1;
    if (updateLcd) showStatus();
  } else if (strcmp(cmd, "LOCKED") == 0) {
    vaultStatus = 2;
    if (updateLcd) showStatus();
  } else if (strncmp(cmd, "PC:", 3) == 0 && updateLcd) {
    lcd.setCursor(0, 1);
    lcd.print(F("                "));
    lcd.setCursor(0, 1);
    char text[17];
    strncpy(text, cmd + 3, 16);
    text[16] = '\0';
    lcd.print(text);
  }
}

// ---------------- RFID ----------------

// Reads block 4 (16 bytes) into buf. Returns false on error or if the card
// is not a MIFARE Classic card.
bool readBlock(byte *buf) {
  MFRC522::PICC_Type type = rfid.PICC_GetType(rfid.uid.sak);
  if (type != MFRC522::PICC_TYPE_MIFARE_1K &&
      type != MFRC522::PICC_TYPE_MIFARE_4K &&
      type != MFRC522::PICC_TYPE_MIFARE_MINI) {
    return false;
  }

  MFRC522::StatusCode status = rfid.PCD_Authenticate(
      MFRC522::PICC_CMD_MF_AUTH_KEY_A, TRAILER_BLOCK, &key, &(rfid.uid));
  if (status != MFRC522::STATUS_OK) return false;

  byte buffer[18];
  byte size = sizeof(buffer);
  status = rfid.MIFARE_Read(DATA_BLOCK, buffer, &size);
  if (status != MFRC522::STATUS_OK) return false;

  memcpy(buf, buffer, 16);
  return true;
}
