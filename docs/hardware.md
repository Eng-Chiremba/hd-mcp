# Board profiles and wiring

Compilation and physical testing are separate. Consult [validation](validation.md) for actual results.

| Target | PlatformIO profile / adapter | Outputs | ADC inputs | I2C |
| --- | --- | --- | --- | --- |
| Arduino Uno ATmega328P | `uno` | 3,5,6,9,10,11 | A0..A5 (14..19) | A4 SDA / A5 SCL |
| Arduino Nano ATmega328P | `nanoatmega328` | 3,5,6,9,10,11 | A0..A5 (14..19) | A4 SDA / A5 SCL |
| Arduino Mega 2560 | `megaatmega2560` | 3,5,6,9,10,11 | A0..A5 (54..59) | 20 SDA / 21 SCL |
| Classic ESP32 DevKit/WROOM | `esp32dev` | 13,14,25,26,27 | 32,33,34,35,36,39 | 21 SDA / 22 SCL |
| Generic ESP32-S3 Dev Module | `esp32s3` | 4,5,6,7,15,16 | 1,2,8,9,10,11 | Default core SDA/SCL (typically 8/9) |
| STM32 Nucleo F401RE | `nucleo_f401re` | D3,D5,D6,D9,D10,D11* | A0..A3* | Disabled in initial profile |
| Raspberry Pi Pico RP2040 | `pico` | 6,7,8,9,10,11 | 26,27,28 | Disabled in initial profile |
| Raspberry Pi Linux | `pi://gpio` | BCM 12,13,16..27 | None | Not implemented |
| Other MCUs / industrial controllers | Extension required | Profile-specific | Profile-specific | Adapter-specific |

*STM32 tool pin numbers are Arduino core numeric constants reported by `connect_device`, not
header labels. Check the Nucleo variant pin map before wiring. Inspect USB identity and choose
the upload profile yourself; USB bridge identity does not establish MCU identity.

ATmega328P boards are 5V logic. Classic ESP32, STM32, Pico and Pi are 3.3V logic: do not apply 5V
to their inputs. A Nano Every, Nano ESP32, Nano 33, STM32 variant, ESP32-C3 or Pi Pico W is a distinct
target, not automatically validated by a similarly named profile. The selected serial interface is
reserved for the bridge. S3 GPIO19/20 are reserved for native USB; 43/44 for UART. The S3 PlatformIO
profile uses the UART interface by default (`USB CDC On Boot: Disabled`). To use native USB in
Arduino IDE, enable USB CDC on boot and connect to the native USB socket. On a two-port board,
UART and native USB can enumerate differently;
choose the port for the sketch's selected interface. Inspect your board's schematic before wiring.

## Minimum motor circuit

Use a driver that accepts **one PWM enable + one direction input**, with active-high enable.
The MCU's PWM GPIO connects to that enable input and direction GPIO to DIR. Connect driver
logic ground and MCU ground. Use an external current-limited motor supply. Add the driver's
required flyback protection, decoupling, enable pulldown and power-cut E-stop. Never connect motor
windings directly to GPIO. Dual-input H bridges need an appropriate wiring/logic adapter.

At duty zero the PWM and DIR go low. At reversal, PWM is removed before DIR changes; no measured
driver-specific dead time or controlled deceleration is provided. Select hardware and application
limits accordingly. Boot/reset leaves unconfigured MCU GPIO high-impedance, so external pulldowns
are required to keep driver enable off. The software stop latch resets on power cycle.

## First feedback experiment

Start with outputs disconnected and a potentiometer wired across the correct ADC supply and
ground, wiper to an allowed ADC pin. Check ADC readings and software stop behavior. Only after
that, use a position sensor mechanically coupled to a safe motor mechanism. Set a low `max_duty`,
verify that positive motor direction increases the sensor value, and start with `ki=kd=0` and a
small `kp` such as 0.001. Sensor polarity must give negative feedback. No motion or PID run should
be assumed safe until its actual wiring, travel limits and stop behavior have been tested.

On Uno/Nano, I2C reserves A4/A5. Mega I2C uses different pins. S3 ADC pins 8/9 cannot be used for
analog feedback while its default I2C bus owns them. The Pi GPIO adapter lacks ADC and
its watchdog shares the Python process. USB-connected microcontrollers provide a stronger cutoff
boundary, though independent hardware safety is still necessary.
