// Execute the compiled Uno machine code under AVR8js, including UART, ADC and timers.
// This is firmware emulation, not a physical hardware test.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {
  CPU, avrInstruction, AVRTimer, timer0Config, timer1Config, timer2Config,
  AVRUSART, usart0Config, AVRADC, adcConfig, AVRIOPort,
  portBConfig, portCConfig, portDConfig,
} = require('avr8js');

const image = new Uint8Array(32768);
const hex = fs.readFileSync(path.join(__dirname, '../firmware/.pio/build/uno/firmware.hex'), 'utf8');
for (const line of hex.trim().split(/\r?\n/)) {
  const bytes = Buffer.from(line.slice(1), 'hex');
  assert.equal(bytes.reduce((sum, n) => sum + n, 0) & 255, 0, 'Intel HEX checksum');
  if (bytes[3] === 0) image.set(bytes.subarray(4, 4 + bytes[0]), bytes.readUInt16BE(1));
}
const cpu = new CPU(new Uint16Array(image.buffer));
new AVRTimer(cpu, timer0Config);
new AVRTimer(cpu, timer1Config);
new AVRTimer(cpu, timer2Config);
new AVRIOPort(cpu, portBConfig);
new AVRIOPort(cpu, portCConfig);
new AVRIOPort(cpu, portDConfig);
const uart = new AVRUSART(cpu, usart0Config, 16000000);
const adc = new AVRADC(cpu, adcConfig);
adc.channelValues[0] = 2.5;
let line = '';
const responses = [];
uart.onByteTransmit = (byte) => {
  if (byte === 10) { responses.push(JSON.parse(line)); line = ''; }
  else line += String.fromCharCode(byte);
};
let lowestStack = 0xffff;
function run(ms) {
  const end = cpu.cycles + ms * 16000;
  while (cpu.cycles < end) {
    avrInstruction(cpu); cpu.tick();
    const sp = cpu.data[0x5d] | (cpu.data[0x5e] << 8);
    if (sp >= 0x100 && sp < lowestStack) lowestStack = sp;
  }
}
let sequence = 0;
function request(cmd, args = {}, expectOk = true) {
  const id = ++sequence;
  const text = JSON.stringify({ id, cmd, ...args }) + '\n';
  for (const byte of Buffer.from(text)) {
    assert.ok(uart.writeByte(byte), 'UART receiver should accept byte');
    run(0.15);
  }
  const deadline = cpu.cycles + 300 * 16000;
  while (!responses.some(r => r.id === id) && cpu.cycles < deadline) run(1);
  const reply = responses.find(r => r.id === id);
  assert.ok(reply, `Firmware did not reply to ${cmd}`);
  assert.equal(reply.ok, expectOk, `${cmd}: ${JSON.stringify(reply)}`);
  return reply.data ?? reply;
}

run(10);
assert.equal(request('hello').protocol, 1);
assert.equal(request('status').armed, false);
request('motor', { duty: 0.1, duration_ms: 100 }, false);
request('configure_motor', { pwm_pin: 3, direction_pin: 5, max_duty: 0.25 });
request('configure_pid', { sensor_pin: 14, setpoint: 900, kp: 1, ki: 1, kd: 0, sample_ms: 20 });
request('arm', { lease_ms: 6000 }, false);
request('arm', { lease_ms: 1000 });
request('motor', { duty: 0.5, duration_ms: 100 }, false);
request('motor', { duty: 0.1, duration_ms: 50 });
assert.ok(request('status').duty > 0);
run(60);
assert.equal(request('status').duty, 0);
request('digital_write', { pin: 3, value: 1 }, false);
request('pid_start', { duration_ms: 1000 });
run(25);
assert.equal(request('status').duty, 0.25);
run(1100);
const expired = request('status');
assert.equal(expired.armed, false);
assert.equal(expired.duty, 0);
assert.equal(expired.pid_active, false);
request('estop');
request('arm', { lease_ms: 1000 }, false);
request('reset_estop');
assert.equal(request('status').armed, false);
request('arm', { lease_ms: 1000 });
request('digital_write', { pin: 6, value: 1 });
assert.equal(request('digital_read', { pin: 6 }).value, 1);
run(1100);
assert.equal(request('digital_read', { pin: 6 }).value, 0);
request('disarm');
request('configure_motor', { pwm_pin: 6, direction_pin: 9, max_duty: 0.25 }, false);
// SRAM starts at 0x100. Check actual static allocation plus at least 64 bytes headroom.
const memory = JSON.parse(fs.readFileSync(path.join(__dirname, '../firmware/.pio/build/uno/memory.json')));
const stackFloor = 0x100 + memory.static_ram;
assert.ok(lowestStack > stackFloor + 64, `Insufficient measured stack headroom: ${lowestStack - stackFloor}`);
console.log(`Compiled Uno firmware: ${sequence} protocol assertions passed; lowest SP=0x${lowestStack.toString(16)}`);
