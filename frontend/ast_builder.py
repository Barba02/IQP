"""ANTLR parse tree -> AST.  A visitor; no ANTLR type escapes this module."""
from __future__ import annotations

from .generated.IsaParser import IsaParser
from .generated.IsaVisitor import IsaVisitor
from . import ast_nodes as A


def _sp(ctx) -> A.Span:
    t = ctx.start
    return A.Span(t.line, t.column + 1)


class AstBuilder(IsaVisitor):
    # ---- program / procs --------------------------------------------------
    def visitProgram(self, ctx):
        self.easter_eggs = []
        procs = [self.visit(p) for p in ctx.proc()]
        return A.Program(procs, span=_sp(ctx), easter_eggs=sorted(set(self.easter_eggs)))

    def visitSignature(self, ctx):
        sp = _sp(ctx)
        self.easter_eggs.append("barba")
        a, b, x, y = "_barba_author", "_barba_beard", "_barba_x", "_barba_y"
        V = lambda n: A.Var(n, span=sp)
        L = lambda pat, term: A.LetStmt(pat, term, span=sp)
        P = lambda n: A.PVar(n, span=sp)
        stmts = [
            L(P(a), A.NewTerm(span=sp)),
            L(P(b), A.NewTerm(span=sp)),
            L(P(a), A.ApplyTerm(A.FName("H", span=sp), V(a), span=sp)),
            L(A.PPair(P(a), P(b), span=sp),
            A.ApplyTerm(A.FName("CX", span=sp), A.PairV(V(a), V(b), span=sp), span=sp)),
            L(P(x), A.MeasureTerm(V(a), span=sp)),
            L(P(y), A.MeasureTerm(V(b), span=sp)),
            A.ReturnStmt(A.PairV(V(x), V(y), span=sp), span=sp),
        ]
        return A.BlockTerm(A.Block(stmts, span=sp), span=sp)
    
    def visitProc(self, ctx):
        params = [self.visit(p) for p in ctx.param()]
        return A.Proc(ctx.ID().getText(), params, self.visit(ctx.type_()), self.visit(ctx.block()), span=_sp(ctx))

    def visitParam(self, ctx):
        return A.Param(ctx.ID().getText(), self.visit(ctx.type_()), span=_sp(ctx))

    # ---- types ------------------------------------------------------------
    def visitUnitType(self, ctx):
        return A.UnitT(span=_sp(ctx))

    def visitQubitType(self, ctx):
        return A.QubitT(span=_sp(ctx))

    def visitBitType(self, ctx):
        return A.BitT(span=_sp(ctx))

    def visitRegType(self, ctx):
        return A.RegT(int(ctx.INT().getText()), span=_sp(ctx))

    def visitFinType(self, ctx):
        return A.FinT(int(ctx.INT().getText()), span=_sp(ctx))

    def visitProdType(self, ctx):
        l, r = ctx.type_()
        return A.ProdT(self.visit(l), self.visit(r), span=_sp(ctx))

    def visitSumType(self, ctx):
        l, r = ctx.type_()
        return A.SumT(self.visit(l), self.visit(r), span=_sp(ctx))

    def visitParenType(self, ctx):
        return self.visit(ctx.type_())

    # ---- blocks and statements --------------------------------------------
    def visitBlock(self, ctx):
        return A.Block([self.visit(s) for s in ctx.stmt()], span=_sp(ctx))

    def visitLetStmt(self, ctx):
        return A.LetStmt(self.visit(ctx.pattern()), self.visit(ctx.term()), span=_sp(ctx))

    def visitIfStmt(self, ctx):
        return A.IfStmt(self.visit(ctx.value()), self.visit(ctx.block(0)), self.visit(ctx.block(1)), span=_sp(ctx))

    def visitDiscardStmt(self, ctx):
        return A.DiscardStmt(self.visit(ctx.value()), span=_sp(ctx))

    def visitSkipStmt(self, ctx):
        return A.SkipStmt(span=_sp(ctx))

    def visitReturnStmt(self, ctx):
        return A.ReturnStmt(self.visit(ctx.value()), span=_sp(ctx))

    # ---- patterns ---------------------------------------------------------
    def visitVarPattern(self, ctx):
        return A.PVar(ctx.ID().getText(), span=_sp(ctx))

    def visitUnitPattern(self, ctx):
        return A.PUnit(span=_sp(ctx))

    def visitPairPattern(self, ctx):
        return A.PPair(self.visit(ctx.pattern(0)), self.visit(ctx.pattern(1)), span=_sp(ctx))

    # ---- terms ------------------------------------------------------------
    def visitValueTerm(self, ctx):
        return A.ValueTerm(self.visit(ctx.value()), span=_sp(ctx))

    def visitBlockTerm(self, ctx):
        return A.BlockTerm(self.visit(ctx.block()), span=_sp(ctx))

    def visitNewTerm(self, ctx):
        return A.NewTerm(span=_sp(ctx))

    def visitApplyTerm(self, ctx):
        return A.ApplyTerm(self.visit(ctx.fqc()), self.visit(ctx.value()), span=_sp(ctx))

    def visitMeasureTerm(self, ctx):
        return A.MeasureTerm(self.visit(ctx.value()), span=_sp(ctx))

    def visitForTerm(self, ctx):
        return A.ForTerm(int(ctx.INT().getText()), ctx.ID().getText(), self.visit(ctx.term()), self.visit(ctx.block()), span=_sp(ctx))

    def visitWhileTerm(self, ctx):
        ids = ctx.ID()
        t_init, t_pred = ctx.term(0), ctx.term(1)
        return A.WhileTerm(
            ids[0].getText(),
            self.visit(t_init),
            self.visit(t_pred),
            ids[1].getText(),
            self.visit(ctx.block(0)),
            ids[2].getText(),
            self.visit(ctx.block(1)),
            span=_sp(ctx),
        )

    def visitCallTerm(self, ctx):
        return A.CallTerm(ctx.ID().getText(), [self.visit(v) for v in ctx.value()], span=_sp(ctx))

    # ---- values -----------------------------------------------------------
    def visitVarValue(self, ctx):
        return A.Var(ctx.ID().getText(), span=_sp(ctx))

    def visitUnitValue(self, ctx):
        return A.UnitV(span=_sp(ctx))

    def visitBitValue(self, ctx):
        return A.BitLit(int(ctx.INT().getText()), span=_sp(ctx))

    def visitPairValue(self, ctx):
        return A.PairV(self.visit(ctx.value(0)), self.visit(ctx.value(1)), span=_sp(ctx))

    def visitInlValue(self, ctx):
        return A.InlV(self.visit(ctx.value()), span=_sp(ctx))

    def visitInrValue(self, ctx):
        return A.InrV(self.visit(ctx.value()), span=_sp(ctx))

    # ---- FQC terms / types -----------------------------------------------
    def visitFqcTimes(self, ctx):
        return A.FTimes(self.visit(ctx.fqc(0)), self.visit(ctx.fqc(1)), span=_sp(ctx))

    def visitFqcPlus(self, ctx):
        return A.FPlus(self.visit(ctx.fqc(0)), self.visit(ctx.fqc(1)), span=_sp(ctx))

    def visitFqcComp(self, ctx):
        return A.FComp(self.visit(ctx.fqc(0)), self.visit(ctx.fqc(1)), span=_sp(ctx))

    def visitFqcStruct(self, ctx):
        return A.FStruct(ctx.ID().getText(), [self.visit(t) for t in ctx.ftype()], span=_sp(ctx))

    def visitFqcApp(self, ctx):
        args = []
        for a in ctx.fqcArg():
            if a.INT() is not None:
                args.append(int(a.INT().getText()))
            else:
                args.append(self.visit(a.fqc()))
        return A.FApp(ctx.ID().getText(), args, span=_sp(ctx))

    def visitFqcName(self, ctx):
        return A.FName(ctx.ID().getText(), span=_sp(ctx))

    def visitFqcParen(self, ctx):
        return self.visit(ctx.fqc())

    def visitFQubit(self, ctx):
        return A.FQubit(span=_sp(ctx))

    def visitFZeroOne(self, ctx):
        return A.FNum(int(ctx.INT().getText()), span=_sp(ctx))

    def visitFTensor(self, ctx):
        return A.FTensorT(self.visit(ctx.ftype(0)), self.visit(ctx.ftype(1)), span=_sp(ctx))

    def visitFSum(self, ctx):
        return A.FSumT(self.visit(ctx.ftype(0)), self.visit(ctx.ftype(1)), span=_sp(ctx))

    def visitFParen(self, ctx):
        return self.visit(ctx.ftype())
