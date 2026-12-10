# RFID Vault

Open and lock a folder on your Windows desktop with an RFID card. An Arduino Uno with an RC522 reader and a 16x2 LCD checks the card; a Python script on the PC encrypts and decrypts the folder.

When locked, the folder **"RFID Vault"** only exists as the encrypted file `RFID Vault.vault`. Hold your card to the reader and the folder appears; hold it again and it is encrypted and gone.

The 3D-printed enclosure for this project is on MakerWorld: https://makerworld.com/de/models/3559008-rfid-case-vault-arduino-uno-r3#profileId-4072754

## Repository layout

```
arduino/rfid_vault/rfid_vault.ino           main sketch: reads the card, talks to the PC, drives the LCD
arduino/rfid_write_key/rfid_write_key.ino   helper sketch: writes your access key to a card
software/rfid_vault.py                      PC script (Windows)
software/*.bat                              double-click helpers for start, stop and autostart
RFID_Gehaeuse.3mf                           3D-printed enclosure
RFID_Stand.3mf / RFID_Stand.stl             desk stand, holds the enclosure at 62.5°
```

| File | Purpose |
|---|---|
| `software/Autostart_Enable.bat` | **recommended:** starts the vault hidden in the background at every sign-in |
| `software/Autostart_Disable.bat` | removes the autostart and stops the background script |
| `software/Stop_Vault.bat` | stops the background script, e.g. before uploading a sketch (the vault gets locked) |
| `software/Start_Vault.bat` | starts the script **with** a console window, handy for troubleshooting |

Created next to `rfid_vault.py` while running (excluded by `.gitignore`):

| File | Purpose |
|---|---|
| `vault.key` | created on the first start – **do not delete it**, or the vault's content is lost |
| `vault.log` | log file – messages and errors when the script runs hidden |

## Parts

- Arduino Uno R3 (or compatible)
- RC522 RFID reader + MIFARE Classic 1K card or tag
- 16x2 character LCD (HD44780, parallel – no I2C backpack needed) + 10 kΩ potentiometer for contrast + 220 Ω resistor for the backlight
- breadboard and jumper wires

## Desk stand

`RFID_Stand.3mf` holds the enclosure at 62.5° on a desk. Two mushroom pegs engage the keyholes in the back panel: set the enclosure onto the pegs about 9 mm above its final position and slide it down until its bottom edge sits on the two support hooks with their front lip. It can only be removed by lifting it again, so pressing a card against the reader cannot knock it out. The cable runs freely through the opening at the bottom and out the back between the rails.

- Stick rubber bumpers into the four recesses (Ø 10.5 × 1 mm) – without them the light stand slides on a smooth desk.
- Print it upright, as it stands. Supports are only needed under the two pegs.
- For stronger pegs, use 4 walls and 100 % infill on them with a modifier: the layer lines run across the load there.

## Wiring

**RC522** (3.3 V only!): SDA → 10, SCK → 13, MOSI → 11, MISO → 12, RST → 9, 3.3V, GND

**16x2 LCD** (LCD pin → Arduino):

| LCD | Arduino |
|---|---|
| 1 VSS | GND |
| 2 VDD | 5V |
| 3 V0 | potentiometer wiper (outer pins to 5V and GND) |
| 4 RS | 7 |
| 5 RW | GND |
| 6 E | 8 |
| 11–14 D4–D7 | 4, 3, 2, A0 |
| 15 A | 5V via 220 Ω |
| 16 K | GND |

Libraries: **MFRC522** by miguelbalboa (Arduino Library Manager), **LiquidCrystal** (bundled with the Arduino IDE).

## Setup

1. **Choose your access key.** Open both sketches and replace the placeholder in this line with your own text (up to 16 characters, the same in both files):
   ```cpp
   const char ACCESS_KEY[17] = "ExampleKey";   // TODO: CHANGE THIS KEY!
   ```
2. **Write the key to a card:** upload `arduino/rfid_write_key/rfid_write_key.ino`, open the Serial Monitor (9600 baud) and hold your card to the reader until it says *Key written*.
3. **Upload the main sketch:** `arduino/rfid_vault/rfid_vault.ino`. The LCD now shows *Hold card near*.
4. **Close the Serial Monitor!** Only one program can use the COM port at a time.
5. **Install Python** from [python.org](https://www.python.org/downloads/) (tick *Add python.exe to PATH*).
6. **Double-click `software/Autostart_Enable.bat`.** It
   - installs `pyserial` and `winotify`,
   - puts a shortcut into your Windows startup folder (Win+R → `shell:startup` shows it),
   - starts the script hidden right away, which creates `vault.key`, creates the folder "RFID Vault" on your desktop and locks it.

From then on nothing needs to be started: after every sign-in the script quietly waits for your card. If the reader is unplugged, it waits until it is back. Only one instance runs at a time.

### Changing the sketch / using the Serial Monitor

While the script runs, it holds the COM port. Run **`Stop_Vault.bat`** first, then upload. Start it again with `Autostart_Enable.bat` (or just sign in again).

## Usage

| Action | Result |
|---|---|
| Hold card (vault locked) | folder appears, Explorer opens, Windows notification, LCD: "Vault: open" |
| Hold card again | folder is encrypted and disappears, LCD: "Vault: locked" |
| 10 minutes without action | auto-lock (`AUTO_LOCK_MINUTES` in the script) |
| Wrong card | LCD "Access denied" + Windows notification |
| `Stop_Vault.bat` / Ctrl+C in the window | vault gets locked, script stops |
| Shutting down with the vault open | folder stays open until the next sign-in and is locked first thing then |

If a file from the vault is still open (e.g. in Word), Windows cannot move the folder. The script reports it ("File open!" on the LCD) and retries every 5 seconds until you close the file.

**Emergency without the card:** run `Stop_Vault.bat`, then `Start_Vault.bat open` from a command prompt in the `software` folder.

## How it works

The Arduino and the PC only exchange text lines over USB at 9600 baud:

| Direction | Line | Meaning |
|---|---|---|
| Arduino → PC | `READY` | sketch has started |
| Arduino → PC | `ACCESS_GRANTED` / `ACCESS_DENIED` | result of the card check |
| PC → Arduino | `OPEN` / `LOCKED` | LCD line 2 shows the vault status |
| PC → Arduino | `PC:<text>` | short message on the LCD (max. 16 characters) |

To lock, the script renames the folder (Windows refuses while a file inside is open), zips it in memory, encrypts it, writes it as a temporary file, decrypts it again as a check and only then replaces `RFID Vault.vault` and deletes the plain folder. Unlocking does the reverse.

The PC side only needs `pyserial` and (optionally) `winotify`; everything else is the Python standard library (`hashlib`, `hmac`, `secrets`, `zipfile`, `ctypes`, `logging`, …).

## Troubleshooting

| Message | Fix |
|---|---|
| `COMx is busy` | close the Serial Monitor / Serial Plotter of the Arduino IDE |
| Card does nothing on the PC | check `vault.log`; is the script running? (Task Manager → Details → `pythonw.exe`) |
| `No Arduino found` | check the USB cable; if needed set `PORT = "COM3"` at the top of the script (the port is shown in the Arduino IDE under Tools → Port) |
| `Python was not found` | install Python from python.org with *Add python.exe to PATH* |
| LCD shows only blocks | adjust the contrast potentiometer |
| Always "Access denied" | the key on the card and `ACCESS_KEY` in the sketch differ – write the card again |
| Window closes immediately | double-click the `.bat`, not the `.py`, so the error stays visible |

## Security note

This is a hobby and learning project, not a security product. The encryption is home-made with the Python standard library (SHAKE-256 key stream + HMAC-SHA256 against tampering). Anyone with a copy of `vault.key` can open the vault without the card, and the card's content can be cloned with any RC522. Do not use it for real secrets.
