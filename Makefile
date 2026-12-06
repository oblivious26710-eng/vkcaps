.PHONY: test plan lint

test:
	python3 -m unittest discover -s tests -t . -v

plan:
	python3 -m agb_core.cli plan example.exe --caps device.json
