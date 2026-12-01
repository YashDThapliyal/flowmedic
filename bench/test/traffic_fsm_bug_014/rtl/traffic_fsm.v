// Traffic light controller for a north-south (NS) / east-west (EW) crossing.
// NS green is the default. NS stays green for at least GREEN_CYCLES and then until a car
// waits on EW (ew_car). EW green always lasts GREEN_CYCLES. Each yellow lasts YELLOW_CYCLES.
// Light encoding: 0 = red, 1 = yellow, 2 = green.
module traffic_fsm #(
    parameter GREEN_CYCLES  = 6,
    parameter YELLOW_CYCLES = 2
) (
    input  wire       clk,
    input  wire       rst,       // synchronous, active high
    input  wire       ew_car,    // a car is waiting on the EW road
    output reg  [1:0] ns_light,
    output reg  [1:0] ew_light
);
    localparam [1:0] RED = 2'd0, YELLOW = 2'd1, GREEN = 2'd2;

    localparam [1:0] NS_GREEN  = 2'd0,
                     NS_YELLOW = 2'd1,
                     EW_GREEN  = 2'd2,
                     EW_YELLOW = 2'd3;

    localparam integer G_LAST_I = GREEN_CYCLES - 1;
    localparam integer Y_LAST_I = YELLOW_CYCLES - 1;
    localparam [3:0]   G_LAST   = G_LAST_I[3:0];   // last cycle of a green phase
    localparam [3:0]   Y_LAST   = Y_LAST_I[3:0];   // last cycle of a yellow phase

    reg [1:0] state, next_state;
    reg [3:0] timer;   // cycles spent in the current state (saturates at G_LAST)

    // Next-state logic.
    always @(*) begin
        next_state = state;
        case (state)
            NS_GREEN:  if (timer == G_LAST && ew_car) next_state = NS_YELLOW;
            NS_YELLOW: if (timer == Y_LAST)           next_state = EW_GREEN;
            EW_GREEN:  if (timer == G_LAST)           next_state = EW_YELLOW;
            EW_YELLOW: if (timer == Y_LAST)           next_state = NS_GREEN;
            default:                                  next_state = NS_GREEN;
        endcase
    end

    // State register and phase timer.
    always @(posedge clk) begin
        if (rst) begin
            state <= NS_GREEN;
            timer <= 4'd0;
        end else begin
            state <= next_state;
            if (next_state != state) timer <= 4'd0;
            else if (timer != G_LAST) timer <= timer + 1'b1;
        end
    end

    always @(posedge clk) begin
        if (rst) state <= NS_GREEN;
    end

    // Light outputs (Moore: depend only on state).
    always @(*) begin
        ns_light = RED;
        ew_light = RED;
        case (state)
            NS_GREEN:  ns_light = GREEN;
            NS_YELLOW: ns_light = YELLOW;
            EW_GREEN:  ew_light = GREEN;
            EW_YELLOW: ew_light = YELLOW;
            default: begin ns_light = RED; ew_light = RED; end
        endcase
    end
endmodule
