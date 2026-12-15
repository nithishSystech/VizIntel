import sys

if len(sys.argv) > 1 and sys.argv[1] == 'research':
    from .research import main
    raise SystemExit(main(sys.argv[2:]))
else:
    from .scraper import main
    main()
