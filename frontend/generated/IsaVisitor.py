# Generated from Isa.g4 by ANTLR 4.13.2
from antlr4 import *
if "." in __name__:
    from .IsaParser import IsaParser
else:
    from IsaParser import IsaParser

# This class defines a complete generic visitor for a parse tree produced by IsaParser.

class IsaVisitor(ParseTreeVisitor):

    # Visit a parse tree produced by IsaParser#program.
    def visitProgram(self, ctx:IsaParser.ProgramContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#proc.
    def visitProc(self, ctx:IsaParser.ProcContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#param.
    def visitParam(self, ctx:IsaParser.ParamContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#SumType.
    def visitSumType(self, ctx:IsaParser.SumTypeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FinType.
    def visitFinType(self, ctx:IsaParser.FinTypeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#BitType.
    def visitBitType(self, ctx:IsaParser.BitTypeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#RegType.
    def visitRegType(self, ctx:IsaParser.RegTypeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#UnitType.
    def visitUnitType(self, ctx:IsaParser.UnitTypeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#ProdType.
    def visitProdType(self, ctx:IsaParser.ProdTypeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#QubitType.
    def visitQubitType(self, ctx:IsaParser.QubitTypeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#ParenType.
    def visitParenType(self, ctx:IsaParser.ParenTypeContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#block.
    def visitBlock(self, ctx:IsaParser.BlockContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#LetStmt.
    def visitLetStmt(self, ctx:IsaParser.LetStmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#IfStmt.
    def visitIfStmt(self, ctx:IsaParser.IfStmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#DiscardStmt.
    def visitDiscardStmt(self, ctx:IsaParser.DiscardStmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#SkipStmt.
    def visitSkipStmt(self, ctx:IsaParser.SkipStmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#ReturnStmt.
    def visitReturnStmt(self, ctx:IsaParser.ReturnStmtContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#VarPattern.
    def visitVarPattern(self, ctx:IsaParser.VarPatternContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#UnitPattern.
    def visitUnitPattern(self, ctx:IsaParser.UnitPatternContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#PairPattern.
    def visitPairPattern(self, ctx:IsaParser.PairPatternContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#ValueTerm.
    def visitValueTerm(self, ctx:IsaParser.ValueTermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#BlockTerm.
    def visitBlockTerm(self, ctx:IsaParser.BlockTermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#NewTerm.
    def visitNewTerm(self, ctx:IsaParser.NewTermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#ApplyTerm.
    def visitApplyTerm(self, ctx:IsaParser.ApplyTermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#MeasureTerm.
    def visitMeasureTerm(self, ctx:IsaParser.MeasureTermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#ForTerm.
    def visitForTerm(self, ctx:IsaParser.ForTermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#WhileTerm.
    def visitWhileTerm(self, ctx:IsaParser.WhileTermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#CallTerm.
    def visitCallTerm(self, ctx:IsaParser.CallTermContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#Signature.
    def visitSignature(self, ctx:IsaParser.SignatureContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#VarValue.
    def visitVarValue(self, ctx:IsaParser.VarValueContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#UnitValue.
    def visitUnitValue(self, ctx:IsaParser.UnitValueContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#BitValue.
    def visitBitValue(self, ctx:IsaParser.BitValueContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#PairValue.
    def visitPairValue(self, ctx:IsaParser.PairValueContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#InlValue.
    def visitInlValue(self, ctx:IsaParser.InlValueContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#InrValue.
    def visitInrValue(self, ctx:IsaParser.InrValueContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FqcApp.
    def visitFqcApp(self, ctx:IsaParser.FqcAppContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FqcPlus.
    def visitFqcPlus(self, ctx:IsaParser.FqcPlusContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FqcStruct.
    def visitFqcStruct(self, ctx:IsaParser.FqcStructContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FqcParen.
    def visitFqcParen(self, ctx:IsaParser.FqcParenContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FqcName.
    def visitFqcName(self, ctx:IsaParser.FqcNameContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FqcComp.
    def visitFqcComp(self, ctx:IsaParser.FqcCompContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FqcTimes.
    def visitFqcTimes(self, ctx:IsaParser.FqcTimesContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#fqcArg.
    def visitFqcArg(self, ctx:IsaParser.FqcArgContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FTensor.
    def visitFTensor(self, ctx:IsaParser.FTensorContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FSum.
    def visitFSum(self, ctx:IsaParser.FSumContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FQubit.
    def visitFQubit(self, ctx:IsaParser.FQubitContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FParen.
    def visitFParen(self, ctx:IsaParser.FParenContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by IsaParser#FZeroOne.
    def visitFZeroOne(self, ctx:IsaParser.FZeroOneContext):
        return self.visitChildren(ctx)



del IsaParser