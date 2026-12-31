import sys

if sys.version_info < (3, 9):
    sys.exit("Spark OS needs Python 3.9 or newer. This one is %d.%d." % sys.version_info[:2])

from spark_os.cli import main  # noqa: E402

sys.exit(main())
