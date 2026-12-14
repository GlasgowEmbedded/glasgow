import logging

from glasgow.applet import GlasgowAppletV2


class ExampleOOTApplet(GlasgowAppletV2):
    logger = logging.getLogger(__name__)
    help = "example out-of-tree applet"
    description = """
    An example of an applet that is loaded from an externally installed package.

    This applet does not implement any functionality.
    """

    @classmethod
    def add_build_arguments(cls, parser, access):
        pass

    def build(self, args):
        pass

    async def run(self, args):
        pass
