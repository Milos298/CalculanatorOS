"""Local Pico electronics tools. Pins use GPIO numbers, not header positions."""
_pwm = None
_clock_synced = False
_last_sync_attempt = None


def sync_clock(force=False):
    """Set the Pico RTC to UTC using MicroPython's NTP helper when connected."""
    global _clock_synced, _last_sync_attempt
    if _clock_synced and not force:
        return True
    try:
        import network
        import ntptime
        if not network.WLAN(network.STA_IF).isconnected():
            return False
        import time
        now = time.time()
        if not force and _last_sync_attempt is not None and 0 <= now - _last_sync_attempt < 60:
            return False
        _last_sync_attempt = now
        ntptime.settime()
        _clock_synced = True
        return True
    except (ImportError, OSError, RuntimeError):
        return False


def adc_voltage(pin):
    if pin not in (26, 27, 28):
        raise ValueError("ADC input must be GPIO 26, 27 or 28.")
    from machine import ADC
    raw = ADC(pin).read_u16()
    return raw * 3.3 / 65535


def pwm_start(pin, frequency, percent):
    global _pwm
    if pin not in tuple(range(23)) + (26, 27, 28):
        raise ValueError("Choose an exposed GPIO pin.")
    if not 1 <= frequency <= 100000 or not 0 <= percent <= 100:
        raise ValueError("Frequency must be 1–100000 Hz and duty 0–100 percent.")
    from machine import Pin, PWM
    pwm_stop()
    _pwm = PWM(Pin(pin))
    try:
        _pwm.freq(frequency)
        _pwm.duty_u16(round(percent * 65535 / 100))
    except Exception:
        pwm_stop()
        raise


def pwm_stop():
    global _pwm
    if _pwm is not None:
        _pwm.deinit()
        _pwm = None


def make_i2c(bus=0, sda=0, scl=1):
    if bus not in (0, 1):
        raise ValueError("I2C bus must be 0 or 1.")
    from machine import I2C, Pin
    return I2C(bus, sda=Pin(sda), scl=Pin(scl), freq=100000)


def oled_text(message, bus=0, sda=0, scl=1, address=0x3C):
    """Draw text on a 128x64 SSD1306 I2C display."""
    import framebuf
    i2c = make_i2c(bus, sda, scl)
    for command in (0xAE, 0x20, 0x00, 0x40, 0xA1, 0xA8, 0x3F, 0xC8,
                    0xD3, 0x00, 0xDA, 0x12, 0xD5, 0x80, 0xD9, 0xF1,
                    0xDB, 0x30, 0x8D, 0x14, 0xA4, 0xA6, 0xAF):
        i2c.writeto(address, bytes((0x80, command)))
    buffer = bytearray(128 * 64 // 8)
    display = framebuf.FrameBuffer(buffer, 128, 64, framebuf.MONO_VLSB)
    for index in range(min(8, (len(message) + 15) // 16)):
        display.text(message[index * 16:index * 16 + 16], 0, index * 8, 1)
    for command in (0x21, 0, 127, 0x22, 0, 7):
        i2c.writeto(address, bytes((0x80, command)))
    i2c.writeto(address, b"\x40" + buffer)


def run_lab(name, argument):
    parts = argument.split()
    try:
        if name == "TIME":
            if parts != ["SYNC"]:
                raise ValueError("Usage: TIME SYNC")
            print("UTC clock synchronized." if sync_clock(True) else "Clock sync unavailable. Connect to Wi-Fi first.")
        elif name == "ADC":
            if len(parts) != 1:
                raise ValueError("Usage: ADC <26|27|28>")
            print("ADC: {:.3f} V (nominal 3.3 V reference)".format(adc_voltage(int(parts[0]))))
        elif name == "PWM":
            if parts == ["OFF"]:
                pwm_stop()
                print("PWM stopped.")
            elif len(parts) == 4 and parts[0].upper() == "ON":
                pwm_start(int(parts[1]), int(parts[2]), float(parts[3].replace(",", ".")))
                print("PWM running. Use PWM OFF to stop.")
            else:
                raise ValueError("Usage: PWM ON <gpio> <Hz> <percent> | PWM OFF")
        elif name == "I2C":
            if len(parts) not in (0, 3):
                raise ValueError("Usage: I2C [bus sda scl]")
            bus = make_i2c(*(int(part) for part in parts)) if parts else make_i2c()
            print("I2C addresses:", ", ".join(hex(addr) for addr in bus.scan()) or "none")
        elif name == "OLED":
            oled_text(argument)
            print("OLED updated (SSD1306 128x64, bus 0, SDA 0, SCL 1).")
    except (ValueError, OSError, ImportError, RuntimeError) as error:
        print("Lab tool:", error)
