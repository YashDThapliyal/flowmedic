"""Run titles: the agent's own `title` when present, deterministic fallbacks otherwise."""
from flowmedic.agent.nodes import Diagnosis
from flowmedic.server.titles import first_sentence, headline, short_title

BASE = {"root_cause": "x", "file": "rtl/a.v", "line": 1, "category": "logic", "confidence": "high"}


def test_diagnosis_title_is_optional():
    assert Diagnosis(**BASE).title == ""
    assert Diagnosis(**BASE, title="FIFO reports full one entry early").title.startswith("FIFO")


def test_title_prefers_the_agents_title():
    assert short_title({"title": "FIFO reports full one entry early.", "root_cause": "Long text."}) == \
        "FIFO reports full one entry early"


def test_fallback_uses_the_first_sentence_cut_at_a_colon():
    diag = {"root_cause": "The PicoRV32 multiplier decoders swap MULHSU and MULHU: funct3=010 selects the wrong one. More."}
    assert headline(diag) == "The PicoRV32 multiplier decoders swap MULHSU and MULHU: funct3=010 selects the wrong one."
    assert short_title(diag) == "The PicoRV32 multiplier decoders swap MULHSU and MULHU"


def test_file_names_and_numbers_do_not_end_a_sentence():
    assert first_sentence("Line 29 of rtl/uart_tx.v uses 0.5 cycles. Then more.") == "Line 29 of rtl/uart_tx.v uses 0.5 cycles."


def test_long_titles_are_clipped_at_a_word_and_no_diagnosis_uses_the_failure():
    title = short_title({"root_cause": "word " * 40})
    assert len(title) <= 81 and title.endswith("…")
    failure = {"test": "muldiv", "message": "out_data expected 4294967295 got 2 at cycle 5700"}
    assert short_title(None, failure).startswith("muldiv fails: out_data expected")


def test_long_headlines_split_at_a_natural_break():
    from flowmedic.server.titles import headline_parts
    head, rest = headline_parts({"root_cause": "The RTL is correct; the testbench's random idle delay (up to 999 cycles) can "
                                               "exceed its own fixed watchdog budget of 4680 cycles, so the watchdog expires. More."})
    assert head == "The RTL is correct." and rest.startswith("The testbench's random idle delay") and rest.endswith("More.")
