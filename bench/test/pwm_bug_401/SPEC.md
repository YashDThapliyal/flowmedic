# pwm: specification

PWM with a 16-cycle period. The output is high for the first `duty` cycles of each period.
A new duty value takes effect at the start of the next period. While `en` is low the output is low
and the counter sits at 0. `period_start` is high in the first cycle of each period.
