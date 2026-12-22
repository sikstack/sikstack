"""Design builds: a design folder's static build, published, listed and served.

A linked checkout's engine uploads its design folder's build (``design/out/``, one
``tar.gz``) with the project's ``workspace`` key; every publish is kept. Members read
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
- ``pages``: which file answers a path (the design host's lookup), and the manifest's
  pages the build cannot answer (the upload's page check).
- ``tokens``: the signed tickets and the design origin's cookies.
- ``store``: the ``design_builds`` rows and the files on disk.
"""
