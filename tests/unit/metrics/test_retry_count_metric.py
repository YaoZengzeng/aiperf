# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from aiperf.common.enums import MetricFlags
from aiperf.metrics.metric_dicts import MetricRecordDict
from aiperf.metrics.types.retry_count_metric import RetryCountMetric
from tests.unit.metrics.conftest import create_record, run_simple_metrics_pipeline


def _record_with_retries(retries: int):
    record = create_record(output_tokens_per_response=5)
    record.request.retry_count = retries
    return record


class TestRetryCountMetric:
    def test_parse_record_returns_retry_count(self) -> None:
        record = _record_with_retries(2)
        metric = RetryCountMetric()
        assert metric.parse_record(record, MetricRecordDict()) == 2

    def test_zero_retries(self) -> None:
        record = _record_with_retries(0)
        metric = RetryCountMetric()
        assert metric.parse_record(record, MetricRecordDict()) == 0

    def test_aggregates_total_retries_over_records(self) -> None:
        records = [
            _record_with_retries(0),
            _record_with_retries(3),
            _record_with_retries(1),
        ]
        results = run_simple_metrics_pipeline(records, RetryCountMetric.tag)
        assert results[RetryCountMetric.tag] == 4

    def test_flags_gate_on_retries_enabled(self) -> None:
        # RETRY_ONLY keeps the metric out of default (no-retry) runs.
        assert RetryCountMetric.has_flags(MetricFlags.RETRY_ONLY)
        assert RetryCountMetric.has_flags(MetricFlags.NO_INDIVIDUAL_RECORDS)
