``PDFDocument.metadata`` decodes ``/Info`` strings as PDF text strings
(UTF-16BE or UTF-16LE with a byte order mark, UTF-8 with a byte order mark,
UTF-8, else PDFDocEncoding), for literal and hexadecimal strings alike, instead
of returning hexadecimal digits or ``bytes``. Undecodable bytes and unpaired
surrogates become U+FFFD
