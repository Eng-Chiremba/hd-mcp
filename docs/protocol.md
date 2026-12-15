# HD MCP wire protocol v1

115200 baud, 8N1, UTF-8 JSON, one object per newline. Maximum complete line is 384 bytes including
newline. Firmware uses a fixed 384-byte JSON document on AVR (512 on other MCUs); object complexity may exhaust it before
line length does. Host sends one request at a time per connection. No unsolicited telemetry.

```json
{"id":1,"cmd":"hello"}
{"id":1,"ok":true,"data":{"protocol":1,"board":"arduino-uno","firmware":"0.1.0","simulated":false,"adc_max":1023,"output_pins":[3,5,6,9,10,11],"analog_pins":[14,15,16,17,18,19]}}
{"id":2,"cmd":"motor","duty":0.1,"duration_ms":250}
{"id":2,"ok":false,"error":"Arm board before writing outputs"}
```

`id` is an integer correlation ID. Protocol negotiation is mandatory. `hello` includes board identity,
ADC full-scale, allowed output/analog pins and simulation status. Unsupported commands return errors.
The transport never automatically replays a timed-out actuator command; execution state is unknown.

| Command | Parameters | Conditions |
| --- | --- | --- |
| `hello`, `status` | None | Any state |
| `arm` | `lease_ms`: 100..5000 | Stop latch cleared |
| `disarm`, `stop`, `estop`, `reset_estop` | None | Any state |
| `configure_motor` | `pwm_pin`, `direction_pin`, `max_duty`: 0.01..1 | Disarmed, distinct allowed pins |
| `configure_pid` | `sensor_pin`, `setpoint`, `kp`, `ki`, `kd`, `sample_ms` | Disarmed, motor configured |
| `motor` | `duty`: -max_duty..max_duty, `duration_ms`: 10..2000 | Armed, motor configured |
| `pid_start` | `duration_ms`: 10..2000 | Armed, PID configured |
| `digital_write` | `pin`, `value`: 0/1 | Armed, no motor pin conflict |
| `digital_read`, `analog_read` | `pin` | Supported pin; digital read does not change mode |
| `i2c_scan` | None | Supported profile, up to 16 results + `truncated` flag |
| `i2c_read` | `address`: 8..119, `register`: 0..255, `length`: 1..16 | Supported profile |
| `i2c_write` | `address`, `register`, `data`: 1..16 bytes | Armed, supported profile |

PID setpoint: 0..adc_max. Gains: finite 0..100. Sample interval: 10..1000 ms. Motor reconfiguration
invalidates PID configuration. GPIO pins previously claimed through digital_write cannot be reassigned
to the motor without a device reset (avoids silent reassignment). Motor/PID start stops other managed
GPIO outputs first. I2C reads write a register pointer and can have device-specific side effects.

`stop` stops managed outputs but keeps the lease. `disarm` additionally revokes it. `estop` disarms
and latches. `reset_estop` clears the latch but leaves the device disarmed. Re-arming renews the lease
but never extends a current motion duration. The earlier of motion deadline and lease deadline wins.
Timer comparisons use wrap-safe uint32 subtraction. Reconnection disarms before exposing tools.

Firmware pin policy, protocol validation and timing enforcement must survive a client bypassing the
Python server. An alternate adapter must implement those rules or explicitly report its limitations.
