
CC=gcc
AR=ar
ADEPT2-8=adept
PYTHON ?= python3
ADEPT_SOURCE ?= ../Adept
ADEPT_BUILD ?= $(ADEPT_SOURCE)/build
CMAKE ?= cmake
SRCDIR=src/backend
OBJDIR=obj
C_SOURCES=$(wildcard $(SRCDIR)/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/AST/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/AST/EXPR/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/AST/POLY/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/AST/TYPE/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/AST/UTIL/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/BRIDGE/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/DRVR/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/LEX/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/PARSE/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/TOKEN/*.c) \
		$(wildcard $(SRCDIR)/INSIGHT/src/UTIL/*.c)
ADEPT_SOURCES=$(wildcard *.adept src/*.adept)
INSIGHT=obj/insight.a
C_OBJECTS=$(C_SOURCES:$(SRCDIR)/%.c=$(OBJDIR)/%.o)
CFLAGS=-c -Wall -I"$(SRCDIR)/include" -I"$(SRCDIR)/INSIGHT/include" -O3 -DADEPT_INSIGHT_BUILD -MMD -MP

release: $(INSIGHT) $(ADEPT_SOURCES)
	"$(ADEPT2-8)" main.adept

debug: $(INSIGHT) $(ADEPT_SOURCES)
	"$(ADEPT2-8)" debug.adept

$(INSIGHT): $(C_OBJECTS)
	$(AR) -rcs $(INSIGHT) $(C_OBJECTS)

$(C_OBJECTS): $(OBJDIR)/%.o : $(SRCDIR)/%.c | out-directories
	$(CC) $(CFLAGS) $< -o $@

clean:
ifeq ($(OS), Windows_NT)
	rmdir /s /q obj/
else
	rm -rf ./obj/
endif

deepclean: clean

out-directories:
ifeq ($(OS), Windows_NT)
	@$(CMAKE) -E make_directory $(sort $(dir $(C_OBJECTS)))
else
	@mkdir -p obj
	@mkdir -p obj/INSIGHT/src
	@mkdir -p obj/INSIGHT/src/AST
	@mkdir -p obj/INSIGHT/src/AST/EXPR
	@mkdir -p obj/INSIGHT/src/AST/POLY
	@mkdir -p obj/INSIGHT/src/AST/TYPE
	@mkdir -p obj/INSIGHT/src/AST/UTIL
	@mkdir -p obj/INSIGHT/src/BRIDGE
	@mkdir -p obj/INSIGHT/src/DRVR
	@mkdir -p obj/INSIGHT/src/LEX
	@mkdir -p obj/INSIGHT/src/PARSE
	@mkdir -p obj/INSIGHT/src/TOKEN
	@mkdir -p obj/INSIGHT/src/UTIL
endif

.PHONY: release debug clean deepclean out-directories test refresh-insight

test: release
	$(PYTHON) tests/test_lsp.py --adept "$(ADEPT2-8)"

# Copy only the generated source and header trees. Local bridge code lives beside INSIGHT.
refresh-insight:
	$(CMAKE) --build "$(ADEPT_BUILD)" --target insight
	$(CMAKE) -E copy_directory "$(ADEPT_SOURCE)/INSIGHT/include" "$(SRCDIR)/INSIGHT/include"
	$(CMAKE) -E copy_directory "$(ADEPT_SOURCE)/INSIGHT/src" "$(SRCDIR)/INSIGHT/src"

-include $(C_OBJECTS:.o=.d)
