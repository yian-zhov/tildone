"""Lists of numbers with fast sums (Fenwick trees). Positions start at 1."""


class Totals:
    def __init__(self, size=0):
        self._tree = [0] * (size + 1)

    def append(self, value):
        """Add a position at the end and return it."""
        position, step = len(self._tree), 1
        while step < position & -position:
            value += self._tree[position - step]
            step *= 2
        self._tree.append(value)
        return position

    def add(self, position, change):
        while position < len(self._tree):
            self._tree[position] += change
            position += position & -position

    def up_to(self, position):
        """The sum of the values from 1 to position."""
        total = 0
        while position:
            total += self._tree[position]
            position -= position & -position
        return total

    def reach(self, wanted):
        """The first position up to which the sum is at least `wanted`, which must be possible."""
        position, step = 0, 1 << (len(self._tree) - 1).bit_length()
        while step:
            following = position + step
            if following < len(self._tree) and self._tree[following] < wanted:
                position = following
                wanted -= self._tree[following]
            step //= 2
        return position + 1
