``jumper``
==========

Each channel continuously drives one or more push-pull outputs from one input. This can translate logic levels between Glasgow I/O banks or fan a signal out to multiple pins, including onboard LEDs. This does not provide bidirectional or open-drain translation. Connect a common ground and connect the outputs only to inputs on the attached hardware.

Write channels as ``OUT=IN`` or ``OUT=OUT=IN``, with the sampled pin always at the right. Each destination may be a pin, a comma-separated list, or a range. For example, ``A0:2=B0`` drives A0, A1, and A2 with the same signal sampled on B0. A trailing ``#`` on a pin inverts it. Optional ``,H`` or ``,L`` on the input pulls its *logical* level high or low. For an inverted input, ``,H`` enables a physical pull-down and ``,L`` enables a physical pull-up. With neither suffix, the input floats when not driven externally.

Add ``@VOLTS`` after a pin or output group to request that voltage for its entire I/O bank or banks. For example, ``@1.8`` sets a fixed voltage and ``@SA`` follows the voltage on port A's sense input. You need to specify the voltage only once per bank. Conflicting pin-associated voltage requests for the same bank are rejected, including requests from different applets in the same assembly. A bank with no voltage request is left unchanged. LEDs have no configurable I/O supply.

For example: sample ``B1`` at 3.3 V with a pull-up, drive ``A1`` at 1.8 V, and drive the LED from the inverted signal. A second channel samples ``A3`` and drives ``B3`` using the same bank voltages.

.. code-block:: console

    $ glasgow run jumper 'LED0#=A1@1.8=B1@3.3,H' 'LED2#=B3=A3,H'

The command exits after configuration. The FPGA continues routing while the jumper bitstream remains loaded and the I/O banks are powered.

CLI reference
-------------

.. _applet.interface.jumper:

.. autoprogram:: glasgow.applet.interface.jumper:JumperApplet._get_argparser_for_sphinx("jumper")
    :prog: glasgow run jumper
