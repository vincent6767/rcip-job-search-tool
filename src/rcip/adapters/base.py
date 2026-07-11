from dataclasses import dataclass


@dataclass
class Employer:
    employer_name: str
    sector: str | None = None
    careers_url: str | None = None
