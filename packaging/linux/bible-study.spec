Name:           bible-study
Version:        %{bible_version}
Release:        %{bible_release}%{?dist}
Summary:        Desktop Bible reader and study application
License:        GPL-2.0-only AND LGPL-2.1-or-later AND OFL-1.1 AND MIT AND CC0-1.0
URL:            https://github.com/icfmp/Bible
Source0:        bible-study-%{version}.tar.gz
BuildRequires:  gcc-c++, cmake, ninja-build, swig, gettext, python3-devel, meson
BuildRequires:  gtk4-devel, libsoup3-devel, gobject-introspection-devel
BuildRequires:  libicu-devel, zlib-ng-compat-devel, bzip2-devel, xz-devel, libzstd-devel
Requires:       python(abi) = %{python3_version}
Requires:       python3-gobject, python3-cairo, python3-babel
Requires:       gobject-introspection
Requires:       gtk4 >= 4.18, libadwaita >= 1.7, libsoup3
Requires:       adwaita-icon-theme, dejavu-sans-fonts, dejavu-serif-fonts, iso-codes, ca-certificates
Recommends:     xdg-desktop-portal

# These are private libraries. Expose neither their provides nor local requires.
%global __provides_exclude_from ^%{_prefix}/lib/bible-study/.*\.so(\..*)?$
%global __requires_exclude ^(libsword|libshumate-1\.0)\.so\..*$
%global _python_bytecompile_extra 0

%description
Read installed Bible translations, compare passages, search, and keep notes
and highlights in a native GTK application. Download resources separately
from the Library.

%prep
%autosetup

%build
# Shared staging builds the native dependencies in private temporary directories.

%install
python3 packaging/linux/stage.py stage "$BIBLE_SOURCE_CACHE" "%{buildroot}"
%find_lang bible

%files -f bible.lang
%{_bindir}/bible-study
%{_prefix}/lib/bible-study/
%{_datadir}/applications/io.github.icfmp.Bible.desktop
%{_datadir}/metainfo/io.github.icfmp.Bible.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/io.github.icfmp.Bible*.png
%{_datadir}/icons/hicolor/*/apps/io.github.icfmp.Bible*.svg
%{_datadir}/fonts/bible-study/
%license %{_datadir}/doc/bible-study/
