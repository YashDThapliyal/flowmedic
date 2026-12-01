# stopwatch: specification

Seconds stopwatch 00..59 (one second = 4 clock cycles). `run` starts/pauses (pausing keeps the phase
within the current second); `clear` restarts at 00; `minute` pulses when 59 rolls over to 00.
