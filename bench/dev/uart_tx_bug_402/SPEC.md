# uart_tx: specification

8N1 UART transmitter, 4 clocks per bit, LSB first, line idles high. A one-cycle `start` pulse while idle
sends `data`; `busy` is high for the whole frame; `done` pulses for one cycle after the stop bit.
A `start` pulse while busy: behavior is not specified (an implementation may ignore it or queue the byte).
