import json

from app.agent import MAX_MODEL_CALLS, Agent, clean
from tests.conftest import ScriptedModel, calls, says


def test_answers_from_the_records_it_found(toolbox):
    model = ScriptedModel(
        calls(("search_orders", {"status": "delayed"})),
        calls(("check_inventory", {"sku": "UMB-300"})),
        says("SO-1003 and SO-1007 are waiting for UMB-300, which has 0 units available."),
    )
    result = Agent(model, toolbox).ask("Which orders are waiting for stock?")

    assert result.outcome == "answered"
    assert [call.tool for call in result.tool_calls] == ["search_orders", "check_inventory"]
    assert [s["order_id"] for s in result.sources if "order_id" in s] == ["SO-1003", "SO-1007"]
    assert [s["warehouse"] for s in result.sources if "warehouse" in s] == ["EAST", "WEST"]


def test_tool_results_are_sent_back_to_the_model(toolbox):
    model = ScriptedModel(
        calls(("search_orders", {"order_id": "SO-1002"}), ("check_inventory", {"sku": "CHR-100"})),
        says("SO-1002 has shipped."),
    )
    Agent(model, toolbox).ask("Where is SO-1002?")

    request, first, second = model.requests[1][-3:]
    assert request["role"] == "assistant"
    assert [first["tool_call_id"], second["tool_call_id"]] == ["call-0", "call-1"]
    assert json.loads(first["content"])["records"][0]["status"] == "shipped"


def test_no_matching_data_gives_a_fixed_answer(toolbox):
    model = ScriptedModel(
        calls(("search_orders", {"order_id": "SO-9999"})), says("SO-9999 ships tomorrow!")
    )
    result = Agent(model, toolbox).ask("Where is SO-9999?")
    assert result.outcome == "no_data"
    assert "tomorrow" not in result.answer


def test_answer_without_a_lookup_is_not_shown(toolbox):
    result = Agent(ScriptedModel(says("Paris.")), toolbox).ask("What is the capital of France?")
    assert result.outcome == "no_lookup"
    assert "Paris" not in result.answer


def test_unknown_id_gets_one_chance_to_be_corrected(toolbox):
    lookup = calls(("search_orders", {"order_id": "SO-1005"}))
    wrong = says("SO-4242 is processing.")

    fixed = Agent(ScriptedModel(lookup, wrong, says("SO-1005 is processing.")), toolbox)
    assert fixed.ask("Is the Driftwood order ready?").outcome == "answered"

    still_wrong = Agent(ScriptedModel(lookup, wrong, wrong), toolbox)
    result = still_wrong.ask("Is the Driftwood order ready?")
    assert result.outcome == "unverified"
    assert "4242" not in result.answer


def test_id_from_the_question_may_be_reported_as_missing(toolbox):
    model = ScriptedModel(
        calls(("search_orders", {"order_id": "SO-1001"}), ("search_orders", {"order_id": "SO-9"})),
        says("SO-1001 was delivered. SO-9 was not found."),
    )
    result = Agent(model, toolbox).ask("Status of so-1001 and so-9?")
    assert result.outcome == "answered"
    assert [source["order_id"] for source in result.sources] == ["SO-1001"]


def test_model_can_recover_from_a_bad_tool_call(toolbox):
    model = ScriptedModel(
        calls(("search_orders", {"status": "late"})),
        calls(("search_orders", {"status": "delayed"})),
        says("SO-1003, SO-1004 and SO-1007 are delayed."),
    )
    result = Agent(model, toolbox).ask("Which orders are late?")
    assert result.outcome == "answered"
    assert result.tool_calls[0].error and result.tool_calls[1].matches == 3


def test_loop_stops_if_the_model_never_answers(toolbox):
    model = ScriptedModel(*[calls(("search_orders", {}))] * (MAX_MODEL_CALLS + 1))
    assert Agent(model, toolbox).ask("List the orders").outcome == "unverified"
    assert len(model.requests) == MAX_MODEL_CALLS


def test_typographic_hyphens_do_not_hide_ids(toolbox):
    lookup = calls(("search_orders", {"order_id": "SO-1002"}))

    result = Agent(ScriptedModel(lookup, says("SO\u20111002 has\u202fshipped.")), toolbox).ask("?")
    assert (result.outcome, result.answer) == ("answered", "SO-1002 has shipped.")

    wrong = says("SO\u20114242 has shipped, like SO-1002.")
    assert Agent(ScriptedModel(lookup, wrong, wrong), toolbox).ask("?").outcome == "unverified"


def test_citation_brackets_become_parentheses():
    assert clean("It has shipped【SO\u20111002】.") == "It has shipped (SO-1002)."
