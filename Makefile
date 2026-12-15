.PHONY: docs test unittest doctest docs_doctest record live package check_dist clean sync rst_auto

PYTHON := $(shell which python)

PROJ_DIR      := .
DOC_DIR       := ${PROJ_DIR}/docs
BUILD_DIR     := ${PROJ_DIR}/build
DIST_DIR      := ${PROJ_DIR}/dist
TEST_DIR      := ${PROJ_DIR}/test
SRC_DIR       := ${PROJ_DIR}/pynyaasi

RANGE_DIR      ?= .
RANGE_TEST_DIR := ${TEST_DIR}/${RANGE_DIR}
RANGE_SRC_DIR  := ${SRC_DIR}/${RANGE_DIR}

COV_TYPES ?= xml term-missing

# RST documentation generation variables
PYTHON_CODE_DIR   := ${SRC_DIR}
RST_DOC_DIR       := ${DOC_DIR}/source/api_doc
PYTHON_CODE_FILES := $(shell find ${PYTHON_CODE_DIR} -name "*.py" ! -name "__*.py" 2>/dev/null)
RST_DOC_FILES     := $(patsubst ${PYTHON_CODE_DIR}/%.py,${RST_DOC_DIR}/%.rst,${PYTHON_CODE_FILES})
PYTHON_NONM_FILES := $(shell find ${PYTHON_CODE_DIR} -name "__init__.py" 2>/dev/null)
RST_NONM_FILES    := $(foreach file,${PYTHON_NONM_FILES},$(patsubst %/__init__.py,%/index.rst,$(patsubst ${PYTHON_CODE_DIR}/%,${RST_DOC_DIR}/%,$(patsubst ${PYTHON_CODE_DIR}/__init__.py,${RST_DOC_DIR}/index.rst,${file}))))

package:
	"$(PYTHON)" -m build --sdist --wheel --outdir "$(DIST_DIR)"

# Check exactly the downloaded or locally built pair without rebuilding it.
check_dist:
	"$(PYTHON)" -I tools/verify_distributions.py --dist-dir "$(DIST_DIR)" $(if $(filter 1,$(CHECK_TYPES)),--check-types)

clean:
	rm -rf ${DIST_DIR} ${BUILD_DIR} *.egg-info

test: unittest

# Keep module examples and independent copies separate from coverage and site tests.
DOCTEST_SCOPE ?= $(SRC_DIR)
# Avoid collecting unrelated parents and Windows directory aliases for an external file.
doctest:
	$(PYTHON) -m pytest -c pytest.ini --confcutdir="$(shell dirname "$(DOCTEST_SCOPE)")" \
		"$(DOCTEST_SCOPE)" -v -W error --doctest-modules \
		--doctest-continue-on-failure -p tools.doctest_plugin \
		-o doctest_optionflags="ELLIPSIS IGNORE_EXCEPTION_DETAIL DONT_ACCEPT_TRUE_FOR_1" \
		$(DOCTEST_ARGS)

# Replay the recorded traffic of test/cassettes, nothing talks to the network (this is what CI runs).
unittest:
	UNITTEST=1 \
		pytest "${RANGE_TEST_DIR}" \
		-sv -m unittest \
		$(shell for type in ${COV_TYPES}; do echo "--cov-report=$$type"; done) \
		--cov="${RANGE_SRC_DIR}" --cov-branch \
		$(if ${MIN_COVERAGE},--cov-fail-under=${MIN_COVERAGE},) \
		$(if ${WORKERS},-n ${WORKERS},) \
		${PYTEST_ARGS}

# Record the cassettes of the tests under RANGE_DIR again from the real sites, see test/cassettes/README.md
record:
	UNITTEST=1 pytest "${RANGE_TEST_DIR}" -sv -m unittest --nyaa-record=rewrite ${PYTEST_ARGS}

# The weekly log must never include pytest's raw exceptions, parameters or captured traffic.
live:
	@report=$$(mktemp .live.XXXXXXXX) || exit 1; \
	trap 'rm -f "$$report"' EXIT; \
	status=0; \
	UNITTEST=1 PYNYAASI_LIVE_REPORT="$$report" "$(PYTHON)" -m pytest "${RANGE_TEST_DIR}" \
		-m unittest -p tools.live_report ${PYTEST_ARGS} --nyaa-record=live -n 0 \
		-W error::pynyaasi.client.NyaaFormatWarning >/dev/null 2>&1 || status=$$?; \
	cat "$$report" || exit 1; \
	grep -q '^Live tests (pytest exit=' "$$report" || { echo 'Live test report unavailable'; exit 1; }; \
	exit "$$status"

docs:
	$(MAKE) -C "${DOC_DIR}" build
	$(PYTHON) -m tools.check_docs html "${DOC_DIR}/build/html"

docs_doctest:
	$(PYTHON) -m pytest -c pytest.ini -v -W error "$(or $(DOCS_DOCTEST_SCOPE),$(DOC_DIR)/source)" $(DOCS_DOCTEST_ARGS)
# Sphinx always builds the entire manual. Keep focused pytest runs focused.
ifeq ($(strip $(DOCS_DOCTEST_SCOPE) $(DOCS_DOCTEST_ARGS)),)
	$(MAKE) -B -C "${DOC_DIR}" contents
	rm -f "${DOC_DIR}/build/doctest/output.txt"
	NO_CONTENTS_BUILD=true $(PYTHON) -m sphinx -E -W --keep-going -b doctest "${DOC_DIR}/source" "${DOC_DIR}/build/doctest"
	$(PYTHON) -m tools.check_docs doctest "${DOC_DIR}/build/doctest"
endif

# Regenerate the enums from the categories and filters that the sites currently offer
sync:
	$(PYTHON) -m tools.nyaasi sync
	$(PYTHON) -m tools.sukebei sync

# RST documentation generation: one page per module, one index per package (auto_rst.py), then the top-level index
rst_auto: ${RST_DOC_FILES} ${RST_NONM_FILES} auto_rst_top_index.py
	python auto_rst_top_index.py -i ${PYTHON_CODE_DIR} -o ${DOC_DIR}/source

${RST_DOC_DIR}/%.rst: ${PYTHON_CODE_DIR}/%.py auto_rst.py Makefile
	@mkdir -p $(dir $@)
	python auto_rst.py -i $< -o $@

# A package index carries the toctree that auto_rst.py builds by listing the package directory, so it goes stale when a module
# or subpackage appears or is edited beside it, not only when __init__.py itself changes: the wildcards need the stem, which is why
# they are deferred to the second expansion. A deleted module cannot make anything out of date: remove its page by hand.
.SECONDEXPANSION:

${RST_DOC_DIR}/%/index.rst: ${PYTHON_CODE_DIR}/%/__init__.py $$(wildcard ${PYTHON_CODE_DIR}/$$*/*.py) $$(wildcard ${PYTHON_CODE_DIR}/$$*/*/__init__.py) auto_rst.py Makefile
	@mkdir -p $(dir $@)
	python auto_rst.py -i $< -o $@

${RST_DOC_DIR}/index.rst: ${PYTHON_CODE_DIR}/__init__.py $(wildcard ${PYTHON_CODE_DIR}/*.py) $(wildcard ${PYTHON_CODE_DIR}/*/__init__.py) auto_rst.py Makefile
	@mkdir -p $(dir $@)
	python auto_rst.py -i $< -o $@
