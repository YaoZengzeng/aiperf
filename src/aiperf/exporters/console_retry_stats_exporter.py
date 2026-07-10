# SPDX-FileCopyrightText: Copyright (c) 2025-2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from rich.console import Console
from rich.table import Table

from aiperf.common.mixins import AIPerfLoggerMixin
from aiperf.common.models import RetryStats
from aiperf.exporters.exporter_config import ExporterConfig


class ConsoleRetryStatsExporter(AIPerfLoggerMixin):
    """Console exporter for HTTP 429 retry statistics.

    Renders a dedicated table summarizing how often requests had to be retried:
    the total number of retries, how many requests were retried, the maximum
    retry count, and the full distribution of retries per retried request. Only
    shown when retries are enabled (``--max-retries`` > 0) and at least one
    request was actually retried.
    """

    def __init__(self, exporter_config: ExporterConfig, **kwargs) -> None:
        super().__init__(**kwargs)
        self._results = exporter_config.results

    async def export(self, console: Console) -> None:
        retry_stats = (
            getattr(self._results, "retry_stats", None) if self._results else None
        )
        if retry_stats is None or not retry_stats.histogram:
            return

        console.print("\n")
        console.print(self._build_summary_table(retry_stats))
        console.print(self._build_distribution_table(retry_stats))
        console.file.flush()

    def _build_summary_table(self, retry_stats: RetryStats) -> Table:
        table = Table(
            title="NVIDIA AIPerf | Retry Summary",
            title_style="bold",
        )
        table.add_column("Metric", justify="right", style="cyan")
        table.add_column("Value", justify="right", style="green")

        retried = retry_stats.retried_requests
        total = retry_stats.total_requests
        pct = (retried / total * 100) if total else 0.0
        avg_per_retried = retry_stats.total_retries / retried if retried else 0.0

        table.add_row("Total Retries", f"{retry_stats.total_retries:,}")
        table.add_row("Requests Retried", f"{retried:,} of {total:,} ({pct:.1f}%)")
        table.add_row("Max Retries (single request)", f"{retry_stats.max_retries:,}")
        table.add_row("Avg Retries (per retried request)", f"{avg_per_retried:.2f}")
        return table

    def _build_distribution_table(self, retry_stats: RetryStats) -> Table:
        table = Table(
            title="NVIDIA AIPerf | Retry Distribution",
            title_style="bold",
        )
        table.add_column("Retries", justify="right", style="cyan")
        table.add_column("Requests", justify="right", style="green")
        table.add_column("% of Retried", justify="right", style="green")

        retried = retry_stats.retried_requests
        for retry_count, num_requests in sorted(retry_stats.histogram.items()):
            pct = (num_requests / retried * 100) if retried else 0.0
            table.add_row(f"{retry_count:,}", f"{num_requests:,}", f"{pct:.1f}%")
        return table
