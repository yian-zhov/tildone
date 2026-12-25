"""The functions of the modules use the default shop."""
import shop


def delegates(part, *names):
    """Functions that call the methods of one part of whatever shop is the default at that time."""
    def delegate(name):
        def call(*args, **options):
            return getattr(getattr(shop.default, part), name)(*args, **options)
        return call
    return tuple(map(delegate, names))
