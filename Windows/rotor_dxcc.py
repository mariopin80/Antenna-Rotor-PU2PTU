"""Consulta offline de prefixos e referências aproximadas das entidades DXCC."""
import csv
from dataclasses import dataclass
from pathlib import Path
import re

from rotor_windows import asset_path

PREFIX = re.compile(r'[A-Z0-9]+(?:/[A-Z0-9]*)?')
MODIFIERS = re.compile(r'\([^)]*\)|\[[^]]*\]|\{[^}]*\}|<[^>]*>|~[^~]*~')


@dataclass(frozen=True)
class Entity:
    prefix: str
    name: str
    code: int
    point: tuple[float, float]

    @property
    def label(self):
        return f'{self.name} ({self.prefix}, DXCC {self.code:03d})'


class DxccCatalog:
    def __init__(self, override=None):
        self.entries = {}
        self.prefixes = {}
        self.exceptions = {}
        bundled = asset_path('cty.csv')
        if override is not None and Path(override).is_file():
            try:
                self.load(override)
                return
            except (ValueError, OSError, csv.Error):
                self.entries.clear()
                self.prefixes.clear()
                self.exceptions.clear()
        self.load(bundled)

    def load(self, file):
        with Path(file).open(encoding='utf-8-sig', newline='') as source:
            for row in csv.reader(source):
                if not row:
                    continue
                prefix, name, code, _, _, _, lat, west, _, aliases = row
                if prefix.startswith('*') or not int(code):
                    continue  # Entidades de concursos WA(E) sem código DXCC próprio.
                entity = Entity(prefix, name, int(code), (float(lat), -float(west)))
                if not (-90 <= entity.point[0] <= 90 and -180 <= entity.point[1] <= 180):
                    raise ValueError('dxcc_unavailable')
                self.entries[entity.label] = entity
                self.prefixes.setdefault(prefix.upper(), set()).add(entity)
                for alias in MODIFIERS.sub('', aliases.rstrip(';')).split():
                    key = alias.lstrip('=').upper()
                    if not PREFIX.fullmatch(key):
                        continue
                    index = self.exceptions if alias.startswith('=') else self.prefixes
                    index.setdefault(key, set()).add(entity)
        if not self.entries:
            raise ValueError('dxcc_unavailable')

    def search(self, text):
        text = text.strip()
        if not text:
            return self.sorted_entities(self.entries.values())
        if text in self.entries:
            return [self.entries[text]]
        code = re.fullmatch(r'(?:DXCC\s+)?([0-9]{1,3})', text, re.IGNORECASE)
        if code:
            return self.sorted_entities(e for e in self.entries.values() if e.code == int(code[1]))
        query = text.upper()
        name_query = text.casefold()
        entities = self.entries.values()
        full_names = [entity for entity in entities if name_query == entity.name.casefold()]
        if full_names:
            return self.sorted_entities(full_names)
        if PREFIX.fullmatch(query):
            if query in self.exceptions:
                return self.sorted_entities(self.exceptions[query])
            matches = {entity for prefix, entries in self.prefixes.items() if prefix.startswith(query)
                       for entity in entries}
            if matches:
                for length in range(len(query), 0, -1):
                    if query[:length] in self.prefixes:
                        matches.update(self.prefixes[query[:length]])
                        break
                return self.sorted_entities(matches)
        names = [entity for entity in entities if name_query in entity.name.casefold()]
        if names:
            return self.sorted_entities(names)
        if PREFIX.fullmatch(query):
            for length in range(len(query) - 1, 0, -1):
                if query[:length] in self.prefixes:
                    return self.sorted_entities(self.prefixes[query[:length]])
        return []

    @staticmethod
    def sorted_entities(entities):
        return sorted(entities, key=lambda entry: (entry.name.casefold(), entry.code))
