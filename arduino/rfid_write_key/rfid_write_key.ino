/*
  RFID Vault – write your access key to a card

  Upload this sketch, open the Serial Monitor (9600 baud) and hold a
  MIFARE Classic 1K card to the reader. ACCESS_KEY is written to block 4.
  Afterwards upload rfid_vault.ino again.

  Use the SAME ACCESS_KEY as in rfid_vault.ino.
  Wiring: see rfid_vault.ino (the LCD is not needed here).
*/

#include <SPI.h>
#include <MFRC522.h>

// ============================================================================
// TODO: CHANGE THIS KEY! Up to 16 characters, same as in rfid_vault.ino.
// ============================================================================
const char ACCESS_KEY[17] = "ExampleKey";

#define SS_PIN  10
#define RST_PIN 9

MFRC522 rfid(SS_PIN, RST_PIN);
MFRC522::MIFARE_Key key;

const byte DATA_BLOCK    = 4;
const byte TRAILER_BLOCK = 7;

void setup() {
  Serial.begin(9600);
  SPI.begin();
  rfid.PCD_Init();
  for (byte i = 0; i < 6; i++) key.keyByte[i] = 0xFF;  // factory default key A

  if (ACCESS_KEY[0] == '\0') {
    Serial.println(F("ACCESS_KEY is empty - set a key first."));
    while (true) {}
  }
  Serial.print(F("Hold a card to the reader to write: "));
  Serial.println(ACCESS_KEY);
}

void loop() {
  if (!rfid.PICC_IsNewCardPresent()) return;
  if (!rfid.PICC_ReadCardSerial())   return;

  MFRC522::StatusCode status = rfid.PCD_Authenticate(
      MFRC522::PICC_CMD_MF_AUTH_KEY_A, TRAILER_BLOCK, &key, &(rfid.uid));
  if (status != MFRC522::STATUS_OK) {
    Serial.print(F("Authentication failed: "));
    Serial.println(rfid.GetStatusCodeName(status));
  } else {
    byte data[16];
    memcpy(data, ACCESS_KEY, 16);   // unused bytes stay 0
    status = rfid.MIFARE_Write(DATA_BLOCK, data, 16);
    if (status == MFRC522::STATUS_OK) {
      Serial.println(F("Key written. Upload rfid_vault.ino again."));
    } else {
      Serial.print(F("Write failed: "));
      Serial.println(rfid.GetStatusCodeName(status));
    }
  }

  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
  delay(2000);
}
