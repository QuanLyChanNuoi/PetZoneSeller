import sys

if __name__ == "__main__":
    if "--shop-browser" in sys.argv:
        from .shop_browser import run_shop_browser

        raise SystemExit(run_shop_browser(sys.argv[1:]))
    from .app import main

    main()
