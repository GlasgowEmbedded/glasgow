``applet``
==========

.. module:: glasgow.applet

An :term:`applet` gives the user a way to interact with a DUT. The :term:`interface class` implements the protocol in gateware and Python. The :term:`applet class` derives from :class:`GlasgowAppletV2` and provides help text, command line arguments, user messages, and a REPL. Its methods translate user requests into calls to the interface class.

Applet lifecycle
----------------

The CLI can run one applet or combine several with the experimental ``glasgow multi`` command. Each applet instance gets its own arguments and shares an :class:`~glasgow.abstract.AbstractAssembly` with the other applets on the device.

1. Register arguments: The CLI calls :py:`add_build_arguments`, :py:`add_setup_arguments`, and either :py:`add_run_arguments` or :py:`add_repl_arguments` on the applet class. Build arguments typically include pins and supplies declared with :meth:`GlasgowAppletArguments.add_ports_arguments`.
2. Parse arguments: The CLI parses the options for the applet.
3. Build gateware: The CLI creates an applet instance and calls :py:`build` with the parsed arguments. The applet constructs its interfaces and allocates ports, registers, and pipes (see :ref:`api-abstract-ports`). All choices that affect the bitstream must be made here.
4. Load gateware: Once all applets have completed steps 1–3, the CLI loads a single bitstream containing their combined gateware onto the device.
5. Configure interfaces: The CLI awaits :py:`setup` for each applet in turn.
6. Execute: The CLI :py:`await`s :py:`run` or :py:`repl`. With ``glasgow multi``, all :py:`run` methods execute concurrently. In the default REPL, applet attributes whose names end in ``iface`` are available as local variables. An applet that omits :py:`run` can still be used in the REPL.

Applet tools and discovery
--------------------------

An applet tool is a related command line utility that runs without a Glasgow device. The tool class derives from :class:`GlasgowAppletTool`, registers options with :py:`add_arguments`, and receives the parsed arguments in :py:`run`. For example, ``glasgow tool memory-25q`` decodes captured SPI traffic offline.

:class:`GlasgowAppletMetadata` and :class:`GlasgowAppletToolMetadata` discover installed applets and tools through Python `entry points <https://docs.python.org/3/library/importlib.metadata.html#entry-points>`_. Register each class in the appropriate group in ``pyproject.toml``, using the same command name for the applet and its tool:

.. code:: toml

    [project.entry-points."glasgow.applet"]
    memory-25q = "glasgow.applet.memory._25q:Memory25QApplet"

    [project.entry-points."glasgow.applet.tool"]
    memory-25q = "glasgow.applet.memory._25q.decode:Memory25QAppletTool"

Applets
-------

.. autoexception:: GlasgowAppletError
.. autoclass:: GlasgowAppletV2
.. autoclass:: GlasgowAppletArguments
.. autoclass:: GlasgowAppletTool
.. autoclass:: GlasgowAppletMetadata
.. autoclass:: GlasgowAppletToolMetadata

Testing applets
---------------

.. autoclass:: GlasgowAppletV2TestCase
.. autofunction:: synthesis_test
.. autofunction:: async_test
.. autofunction:: applet_v2_simulation_test
.. autofunction:: applet_v2_hardware_test
