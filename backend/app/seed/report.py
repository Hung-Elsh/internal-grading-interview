"""Per-file import counts and rejection reasons for a seed run."""

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class FileReport:
    imported: int = 0
    rejected: list[str] = field(default_factory=list)


@dataclass
class SeedReport:
    files: dict[str, FileReport] = field(default_factory=dict)

    def imported(self, source: str) -> None:
        self.files.setdefault(source, FileReport()).imported += 1

    def reject(self, source: str, row_id: str, reason: str) -> None:
        self.files.setdefault(source, FileReport()).rejected.append(f"{row_id}: {reason}")
        logger.warning("Rejected %s row %s: %s", source, row_id, reason)

    def log_summary(self) -> None:
        for source, report in self.files.items():
            logger.info("%-28s imported=%d rejected=%d", source, report.imported, len(report.rejected))
            for reason in report.rejected:
                logger.info("    rejected %s", reason)

    @property
    def total_rejected(self) -> int:
        return sum(len(r.rejected) for r in self.files.values())
