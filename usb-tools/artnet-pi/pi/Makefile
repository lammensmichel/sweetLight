CC      ?= gcc
CFLAGS  ?= -O2 -Wall -Wextra -pthread -I/usr/include/libftdi1
LIBS    ?= -lftdi1 -lusb-1.0
PREFIX  ?= /usr/local

all: artnet2dmx

artnet2dmx: artnet2dmx.c tampon.h
	$(CC) $(CFLAGS) -o $@ $< $(LIBS)

clean:
	rm -f artnet2dmx

install: artnet2dmx
	install -m 0755 artnet2dmx $(DESTDIR)$(PREFIX)/bin/artnet2dmx

.PHONY: all clean install
