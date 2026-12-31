#!/bin/sh
# Read metadata only. No writes, debugfs mounts, device opens or bus probes.
LC_ALL=C
export LC_ALL
row() { printf '%s\t%s\t%s\n' "$1" "$2" "$3"; }
first() {
    if [ -r "$1" ]; then
        tr '\000\t\n' '   ' < "$1" | cut -c1-180
    fi
}
paths() {
    key=$1; level=$2; shift 2
    for f in "$@"; do
        [ -e "$f" ] || continue
        row "$key" "$level" "$f"
    done
}
row System kernel "$(uname -r)"
row System arch "$(uname -m)"
dt=/proc/device-tree
[ -d "$dt" ] || dt=/sys/firmware/devicetree/base
row System model "$(first "$dt/model")"
row System compatible "$(first "$dt/compatible")"
row System stdout "$(first "$dt/chosen/stdout-path")"
row System console "$(first /sys/class/tty/console/active)"
paths GPIO device /dev/gpiochip*
paths GPIO class /sys/class/gpio/gpiochip* /sys/bus/gpio/devices/gpiochip*
for g in /sys/class/gpio/gpiochip*; do
    [ -d "$g" ] || continue
    row GPIO info "$g label=$(first "$g/label") lines=$(first "$g/ngpio")"
done
paths I2C device /dev/i2c-*
paths I2C class /sys/class/i2c-adapter/i2c-* /sys/bus/i2c/devices/i2c-*
paths SPI device /dev/spidev*
paths SPI class /sys/class/spi_master/spi* /sys/bus/spi/devices/spi*
paths UART console-candidate /dev/ttyGS[0-9]*
paths UART device /dev/ttyS[0-9]* /dev/ttyAMA* /dev/ttyUSB* /dev/ttyACM* /dev/ttyESP* /dev/ttyLP* /dev/ttySIF* /dev/ttyUL*
paths UART class /sys/class/tty/ttyS[0-9]* /sys/class/tty/ttyESP* /sys/class/tty/ttyAMA*
paths PWM class /sys/class/pwm/pwmchip*
for f in /sys/class/pwm/pwmchip*/npwm; do
    [ -r "$f" ] && row PWM info "$f $(first "$f")"
done
paths ADC channel /sys/bus/iio/devices/iio:device*/in_voltage*raw
paths ADC candidate /dev/iio:device* /sys/bus/iio/devices/iio:device*
for f in /sys/bus/iio/devices/iio:device*/name; do
    [ -r "$f" ] && row ADC info "$f $(first "$f")"
done
paths Timers class /sys/devices/system/clocksource/clocksource* /sys/devices/system/clockevents/clockevent*
for f in /sys/devices/system/clocksource/clocksource*/current_clocksource /sys/devices/system/clockevents/clockevent*/current_device; do
    [ -r "$f" ] && row Timers info "$f $(first "$f")"
done
paths Interrupts proc /proc/interrupts
if [ -r /proc/interrupts ]; then
    head -n 48 /proc/interrupts | tr '\t' ' ' | while IFS= read -r r; do row Interrupts info "$r"; done
fi
for base in "$dt" "$dt"/soc* "$dt"/soc*/bus* "$dt"/bus*; do
    [ -d "$base" ] || continue
    for dir in "$base"/*; do
        [ -d "$dir" ] || continue
        case "${dir##*/}" in
          gpio*|pinctrl*) key=GPIO;;
          i2c*) key=I2C;;
          spi*) key=SPI;;
          uart*|serial*) key=UART;;
          pwm*|ledc*) key=PWM;;
          *adc*) key=ADC;;
          timer*|systimer*) key=Timers;;
          interrupt-controller*) key=Interrupts;;
          *) continue;;
        esac
        if [ -r "$dir/gpio-reserved-ranges" ] && command -v od >/dev/null 2>&1; then
            ranges=$(od -An -tx1 -v "$dir/gpio-reserved-ranges" | tr -d ' \n')
            [ -z "$ranges" ] || row GPIO reserved "$ranges"
        fi
        status=$(first "$dir/status")
        row "$key" tree "$dir status=${status:-unspecified} $(first "$dir/compatible")"
    done
done
row System complete yes
