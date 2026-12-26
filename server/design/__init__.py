"""Design builds: a design folder's static build, published, listed and served.

A linked checkout's engine uploads its design folder's build (``design/out/``, one
``tar.gz``) with the project's ``workspace`` key. A project keeps its newest builds and every shared
or signed one (``limits.design_keep_builds``). Members read
the list and a build's manifest on ``/app/``; each build is served on the user-pages
domain (``server.design_serve``), a registrable domain of its own: top level at its
friendly name, entered by a short-lived ticket a member's session mints or by the build's
share link while sharing is on; framed in the members' viewer through a frame session's
own host, with no cookie.

- ``settings``: the environment (the builds folder, the user-pages and legacy patterns,
  the secret) and the caps.
- ``names``: a build's friendly name, its host's one label.
- ``sessions``: the viewer's frame sessions, a cookie-less host per member and build.
- ``unpack``: the upload's safe unpacking under the caps.
- ``manifest``: the one reading of a build's manifest (its pages, their states, the
  options page and the round, in the order their numbers give), and why an upload is
  refused for one.
- ``pages``: which file answers a path (the design host's lookup), and a page's address.
- ``tokens``: the signed tickets and the design origin's cookies.
- ``store``: the ``design_builds`` rows and the files on disk.
"""
