# traffic_fsm: specification

NS/EW traffic lights. NS green by default; NS stays green for at least 6 cycles and then until a car
waits on EW (`ew_car`). Yellow lasts 2 cycles. EW green always lasts 6 cycles. Never both green.
