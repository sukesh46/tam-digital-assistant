"""Phase 6 fix — DynamoDB UpdateExpression must alias reserved words."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from agent.pipeline.progress import Progress


def test_flush_aliases_reserved_percent_keyword() -> None:
    with patch("agent.pipeline.progress.boto3") as boto3_mod:
        table = MagicMock()
        boto3_mod.resource.return_value.Table.return_value = table
        with patch("agent.pipeline.progress.load_settings") as ls:
            ls.return_value.AWS_REGION = "ap-south-1"
            ls.return_value.JOBS_TABLE = "jobs"
            p = Progress("job-1")
            p.set_running()
            kwargs = table.update_item.call_args.kwargs
            expr = kwargs["UpdateExpression"]
            names = kwargs["ExpressionAttributeNames"]
            assert "percent" not in expr.replace("#percent", "")
            assert "#percent" in expr
            assert names["#percent"] == "percent"
            assert "#s" in names  # status
