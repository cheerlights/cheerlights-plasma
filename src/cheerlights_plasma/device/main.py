# Runs on power-up. Installed by cheerlights-plasma (https://github.com/cheerlights/cheerlights-plasma).
import watch

watch.start()  # first, so it also covers a stop while the rest loads

import app  # noqa: E402

app.main()
