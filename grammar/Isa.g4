/*
 * Concrete syntax for the language of Barbieri, "A Unified Programming Language for
 * Quantum Computation".  The paper defines the abstract syntax (§7.1, §14.1, §15.2)
 * and one imperative example (§10).  Every form below is a direct transliteration of
 * a paper form (see docs/syntax.md for the form-by-form correspondence).  Forms that
 * the paper mentions but the v1 scope excludes (sums, fin(n), registers, procedure
 * calls) are accepted here only so that the semantic analyser can report them as
 * "unsupported" with a source position instead of failing with a parse error.
 */
grammar Isa;

program : proc+ EOF ;

proc    : 'proc' ID '(' (param (',' param)*)? ')' '->' type block ;
param   : ID ':' type ;

// ---- source types:  1 | qubit | bit | A (x) B  (and, unsupported in v1, A + B, fin[n], qubit[n])
type
    : 'unit'                       # UnitType
    | 'qubit'                      # QubitType
    | 'bit'                        # BitType
    | 'qubit' '[' INT ']'          # RegType
    | 'fin' '[' INT ']'            # FinType
    | <assoc=right> type '*' type  # ProdType
    | type '+' type                # SumType
    | '(' type ')'                 # ParenType
    ;

block   : '{' stmt* '}' ;

stmt
    : pattern ':=' term ';'                        # LetStmt
    | 'if' value 'then' block 'else' block         # IfStmt
    | 'discard' '(' value ')' ';'                  # DiscardStmt
    | 'skip' ';'                                   # SkipStmt
    | 'return' value ';'                           # ReturnStmt
    ;

pattern
    : ID                           # VarPattern
    | '(' ')'                      # UnitPattern
    | '(' pattern ',' pattern ')'  # PairPattern
    ;

term
    : value                                                        # ValueTerm
    | block                                                        # BlockTerm
    | 'new' '(' ')'                                                # NewTerm
    | 'apply' '[' fqc ']' '(' value ')'                            # ApplyTerm
    | 'measure' '(' value ')'                                      # MeasureTerm
    | 'for' '[' INT ']' ID ':=' term block                         # ForTerm
    | 'while' ID ':=' term '{'
          'measure' term ';'
          'continue' ID '=>' block
          'exit' ID '=>' block
      '}'                                                          # WhileTerm
    | ID '(' (value (',' value)*)? ')'                             # CallTerm
    | 'barba' '(' ')'                                              # Signature
    ;

value
    : ID                           # VarValue
    | '(' ')'                      # UnitValue
    | INT                          # BitValue
    | '(' value ',' value ')'      # PairValue
    | 'inl' value                  # InlValue
    | 'inr' value                  # InrValue
    ;

// ---- FQC terms (paper §8): u : A <-> B.   Proposed concrete syntax, see docs/syntax.md.
//   v @ u        composition  v o u  (u first)        u + v   direct sum    u * v   tensor
//   NAME         named term from the prelude (X, H, CX, ...)
//   NAME[T,..]   structural combinator / identity with type arguments (id[qubit], swap_times[qubit,qubit], ...)
//   NAME(args)   phase(a,d), inv(u), ctrl(u)
fqc
    : <assoc=left> fqc '*' fqc                     # FqcTimes
    | <assoc=left> fqc '+' fqc                     # FqcPlus
    | <assoc=left> fqc '@' fqc                     # FqcComp
    | ID '[' ftype (',' ftype)* ']'                # FqcStruct
    | ID '(' fqcArg (',' fqcArg)* ')'              # FqcApp
    | ID                                           # FqcName
    | '(' fqc ')'                                  # FqcParen
    ;

fqcArg  : fqc | INT ;

ftype
    : 'qubit'                      # FQubit
    | INT                          # FZeroOne
    | <assoc=left> ftype '*' ftype # FTensor
    | ftype '+' ftype              # FSum
    | '(' ftype ')'                # FParen
    ;

ID      : [a-zA-Z_] [a-zA-Z_0-9]* ;
INT     : [0-9]+ ;
LINE_COMMENT  : '//' ~[\r\n]*  -> skip ;
BLOCK_COMMENT : '/*' .*? '*/'  -> skip ;
WS      : [ \t\r\n]+ -> skip ;
