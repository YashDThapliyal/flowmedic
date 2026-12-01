# counter: specification

Up/down modulo counter, WIDTH=4, counting 0..MAX (MAX=9).
- `rst` (synchronous, active high): count returns to 0.
- `en` high: count up (`up`=1) or down (`up`=0) by one per clock; from MAX up wraps to 0, from 0 down wraps to MAX.
- `en` low: count holds.
- `wrap`: high in the cycle where an enabled count is about to wrap. Its value while `rst` is high is not specified.
