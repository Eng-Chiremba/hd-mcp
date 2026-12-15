// HD MCP - Copyright (c) 2026 Chessmore Chiremba. MIT License.
#pragma once

#include <Arduino.h>

/**
 * Cooperative HD MCP firmware bridge. Call update() frequently from loop().
 * One bridge/Stream may be active at a time. No dynamic allocation is used.
 */
class HDMCPBridge {
 public:
  HDMCPBridge() = default;
  HDMCPBridge(const HDMCPBridge &) = delete;
  HDMCPBridge &operator=(const HDMCPBridge &) = delete;

  /** Attach an already initialized Stream and start disarmed. Preserves stop latch.
   * Returns false when another HDMCPBridge instance owns the hardware bridge.
   * The Stream must outlive this bridge; do not send debug text on that Stream.
   */
  bool begin(Stream &serial);

  /** Service protocol, output leases and onboard PID. Never call from an ISR.
   * Other sketch work must not block this function from running regularly.
   */
  void update();

  /** Stop all managed outputs, disarm, and release this bridge's Stream. */
  void end();
};

/** Convenient singleton, like Arduino's Serial/Wire objects. */
extern HDMCPBridge HDMCP;
