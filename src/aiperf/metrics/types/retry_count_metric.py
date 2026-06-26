# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from aiperf.common.enums import GenericMetricUnit, MetricFlags
from aiperf.common.models import ParsedResponseRecord
from aiperf.metrics.base_aggregate_counter_metric import BaseAggregateCounterMetric
from aiperf.metrics.metric_dicts import MetricRecordDict


class RetryCountMetric(BaseAggregateCounterMetric[int]):
    """Total number of HTTP 429 retries across all successful requests.

    Each request that the server rejected with HTTP 429 (Too Many Requests) and
    that subsequently succeeded after one or more retries contributes its retry
    count to this total. Requests accepted on the first attempt contribute 0.
    Requests that exhausted all retries remain errors and are counted by
    ``error_request_count`` instead.

    This metric is only computed/shown when retries are enabled
    (``--max-retries`` > 0); see ``MetricFlags.RETRY_ONLY``.

    Formula:
        ```
        Retry Count = Sum(retry_count for each successful request)
        ```
    """

    tag = "retry_count"
    header = "Retry Count"
    short_header = "Retries"
    short_header_hide_unit = True
    unit = GenericMetricUnit.COUNT
    display_order = 1150
    flags = MetricFlags.RETRY_ONLY | MetricFlags.NO_INDIVIDUAL_RECORDS
    required_metrics = None

    def _parse_record(
        self,
        record: ParsedResponseRecord,
        record_metrics: MetricRecordDict,
    ) -> int:
        """Return the number of retries performed for this request."""
        return record.request.retry_count
