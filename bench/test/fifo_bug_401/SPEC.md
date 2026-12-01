# fifo: specification

Synchronous FIFO, WIDTH=8, DEPTH=4 (power of two), with full/empty flags and an occupancy count.
- A write (`wr_en`) when not full stores `wr_data`; a write when full is ignored.
- A read (`rd_en`) when not empty pops the oldest entry; `rd_data` shows it one cycle later and holds until the next read. A read when empty is ignored.
- A read and a write in the same cycle when the FIFO is neither full nor empty both happen.
- A read and a write in the same cycle while the FIFO is full: behavior is not specified.
