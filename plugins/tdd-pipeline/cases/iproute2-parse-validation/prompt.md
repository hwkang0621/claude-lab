A script passed a negative rate to tc by mistake, `tc qdisc add dev eth0 root tbf rate -1mbit burst 32kbit latency 400ms`, and tc accepted it. The same happens with a negative time such as `delay -5ms` and with values too large to represent such as `1e400`: no error, and the negative number turns into a huge unsigned value that goes to the kernel.

Make the shared parsers for time, rate and size values reject negative values, out-of-range values and empty strings with an error. Ordinary values must keep parsing as they do now.

- Build: `./configure && make -j4 SUBDIRS=lib` (building lib/ is enough)
- Requirements are in `specs/`.
