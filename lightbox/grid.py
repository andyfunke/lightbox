"""The layout. A position is an arbitrary address; it carries no order or meaning."""
import random


class Grid:
    def __init__(self, ids, seed=0, width=64):
        ids = list(ids)
        slots = list(range(len(ids)))
        random.Random(seed).shuffle(slots)
        self.width = width
        self.pos = {i: (s // width, s % width) for i, s in zip(ids, slots)}
        self.cell = {}

    def light(self, ident, value):
        self.cell[self.pos[ident]] = value

    def lit(self, ident):
        return self.pos[ident] in self.cell

    def value(self, ident):
        return self.cell.get(self.pos[ident])
