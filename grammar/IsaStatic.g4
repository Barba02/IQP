/*
 * Size-parameterised procedures  proc f[n](q: qubit[n])  on top of Isa.g4.  Not part of the paper.
 *
 * A rule below replaces the rule of the same name in Isa.g4; all other rules are imported.
 * This parser is used only for files that declare a size parameter, and everything it adds is
 * expanded away (semantic/static_elab.py) before semantic analysis.
 *
 * Regenerate (from this folder):
 *   java -jar antlr-4.13.2-complete.jar -Dlanguage=Python3 -visitor -no-listener -o ../frontend/generated_static IsaStatic.g4
 */
grammar IsaStatic;

import Isa;

proc    : 'proc' ID ('[' ID ']')? '(' (param (',' param)*)? ')' '->' type block ;

type
    : 'unit'                       # UnitType
    | 'qubit'                      # QubitType
    | 'bit'                        # BitType
    | 'qubit' '[' cexpr ']'        # RegType
    | 'bit' '[' cexpr ']'          # BitRegType
    | 'fin' '[' INT ']'            # FinType
    | <assoc=right> type '*' type  # ProdType
    | type '+' type                # SumType
    | '(' type ')'                 # ParenType
    ;

stmt
    : pattern ':=' term ';'                        # LetStmt
    | 'if' value 'then' block 'else' block         # IfStmt
    | 'discard' '(' value ')' ';'                  # DiscardStmt
    | 'skip' ';'                                   # SkipStmt
    | 'return' value ';'                           # ReturnStmt
    | 'for' ID 'in' cexpr '..' cexpr block         # RangeStmt
    ;

pattern
    : ID                           # VarPattern
    | '(' ')'                      # UnitPattern
    | '(' pattern ',' pattern ')'  # PairPattern
    | ID '[' cexpr ']'             # IndexPattern
    ;

value
    : ID                           # VarValue
    | '(' ')'                      # UnitValue
    | INT                          # BitValue
    | '(' value ',' value ')'      # PairValue
    | 'inl' value                  # InlValue
    | 'inr' value                  # InrValue
    | ID '[' cexpr ']'             # IndexValue
    ;

fqc
    : <assoc=left> fqc '*' fqc                     # FqcTimes
    | <assoc=left> fqc '+' fqc                     # FqcPlus
    | <assoc=left> fqc '@' fqc                     # FqcComp
    | ID '[' ftype (',' ftype)* ']'                # FqcStruct
    | ID '(' cexpr ',' cexpr ')'                   # FqcNum
    | ID '(' fqcArg (',' fqcArg)* ')'              # FqcApp
    | ID                                           # FqcName
    | '(' fqc ')'                                  # FqcParen
    ;

// compile-time integer expressions (sizes, indices, phase arguments); '/' rounds down
cexpr
    : cexpr op=('*' | '/') cexpr   # CMul
    | cexpr op=('+' | '-') cexpr   # CAdd
    | INT                          # CInt
    | ID                           # CName
    | '(' cexpr ')'                # CParen
    ;
