"""python -m data_engineering <generate|loadtest|warehouse|quality> [options]"""

import sys

from data_engineering import loadtest, quality, synthetic, warehouse

COMMANDS = {
    "generate": synthetic.main,
    "loadtest": loadtest.main,
    "warehouse": warehouse.main,
    "quality": quality.main,
}


def main():

    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        print("commands:", ", ".join(COMMANDS))
        return 2

    return COMMANDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
