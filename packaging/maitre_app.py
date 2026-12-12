import sys

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        from maitre import selftest
        selftest.prepare()            # before anything imports maitre.config
        i = sys.argv.index("--self-test")
        sys.exit(selftest.main(sys.argv[i + 1] if len(sys.argv) > i + 1 else None))
    from maitre.desktop import main
    main()
