import asyncio

from src.graph.graph import app
from tests.e2e.conftest import INITIAL_STATE

V1_STATE_KEYS = {
    "research_question",
    "min_year",
    "inclusion_criteria",
    "exclusion_criteria",
    "additional_info",
    "target_output_count",
    "raw_papers",
    "screening_results",
    "extracted_papers",
    "current_step",
    "status_message",
}


def test_graph_compiles_with_the_v1_nodes():
    assert set(app.get_graph().nodes) >= {
        "pre_search",
        "search_agent",
        "pre_screening",
        "screening_agent",
        "pre_document_processing",
        "document_processing_node",
        "pre_extraction",
        "extraction_node",
    }


def test_full_fake_run_completes_with_the_v1_state_shape(final_state):
    assert set(final_state) == V1_STATE_KEYS
    assert final_state["current_step"] == "completed"
    assert len(final_state["raw_papers"]) == 5
    buckets = final_state["screening_results"]
    assert {name: len(papers) for name, papers in buckets.items()} == {
        "included_papers": 2,
        "excluded_papers": 1,
        "uncertain_papers": 1,
        "failed_papers": 1,
    }
    # The two included records share a DOI: one library paper, extracted once; the uncertain
    # paper goes downstream too (#37) and keeps its tag
    assert [
        (entry["paper"]["title"], entry["screening_decision"])
        for entry in final_state["extracted_papers"]
    ] == [
        (buckets["included_papers"][0]["paper"]["title"], "include"),
        (buckets["uncertain_papers"][0]["paper"]["title"], "uncertain"),
    ]
    for paper in buckets["included_papers"]:
        assert paper["paper"]["pdf_status"] == "Downloaded"
        assert paper["context_mode"] == "full"
        assert {block["section"] for block in paper["context_blocks"]} == {"full"}


def test_the_store_node_closes_the_run_and_persists_screenings_and_extractions(fake_surface):
    from src.db.repository import get_repository
    from src.graph.graph import app

    repository = get_repository()
    review_id = 1
    repository.create_run("Q", {}, {})
    state = asyncio.run(app.ainvoke({**INITIAL_STATE, "review_id": review_id}))

    assert state["current_step"] == "completed"
    assert {row.decision for row in repository.list_latest_screenings(review_id)} >= {"include"}
    fields = {row.field for row in repository.list_latest_extractions(1)}
    assert fields == {"paper_type", "method", "dataset", "task", "main_findings", "limitations"}
