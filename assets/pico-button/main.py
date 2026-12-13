from machine import Pin
from time import sleep_ms, ticks_diff, ticks_ms

# Original non-wireless Raspberry Pi Pico (RP2040).
button = Pin(15, Pin.IN, Pin.PULL_UP)
led = Pin(25, Pin.OUT, value=0)
stable = button.value()
candidate = stable
changed_at = ticks_ms()
led_command = 0

while True:
    now = ticks_ms()
    sample = button.value()
    if sample != candidate:
        candidate = sample
        changed_at = now
    elif candidate != stable and ticks_diff(now, changed_at) >= 30:
        stable = candidate
        if stable == 0:
            led_command = 1 - led_command
            led.value(led_command)
            print("led_command=", led_command, sep="")
    sleep_ms(5)
