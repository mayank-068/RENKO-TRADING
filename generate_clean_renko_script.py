with open(r'F:\Antigravity Folder\RENKO_Equal_Authority_EMA_Supertrend_3Model_Audited_ORIGINAL_BACKUP.pine', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Update the range filter inputs so user can properly filter out the exact choppy consolidation shown in the video
old_range_inputs = '''groupOptimization = "Entry Quality / Baseline Comparison"
optimizationMode = input.string("Improved", "Test Mode", options=["Baseline", "Improved"], group=groupOptimization)
useRangeFilter = input.bool(true, "Filter Compressed Sideways Markets", group=groupOptimization)
rangeLookbackBricks = input.int(10, "MA Slope Lookback (Chart Bars)", minval=2, maxval=100, group=groupOptimization)
rangeMaxCloudWidthBricks = input.float(0.35, "Range: Maximum Cloud Width (Bricks)", minval=0.0, step=0.05, group=groupOptimization)
rangeMaxFastSlopeBricks = input.float(0.35, "Range: Maximum Fast-MA Slope (Bricks)", minval=0.0, step=0.05, group=groupOptimization)'''

new_range_inputs = '''groupOptimization = "Entry Quality / Baseline Comparison"
optimizationMode = input.string("Improved", "Test Mode", options=["Baseline", "Improved"], group=groupOptimization)
useRangeFilter = input.bool(true, "Filter Compressed Sideways Markets (Anti-Chop)", group=groupOptimization)
rangeLookbackBricks = input.int(10, "MA Slope Lookback (Chart Bars)", minval=2, maxval=100, group=groupOptimization)
rangeMaxCloudWidthBricks = input.float(0.75, "Range: Maximum Cloud Width (Bricks)", minval=0.0, step=0.05, group=groupOptimization, tooltip="Increase to 0.75-1.0 to block trades when EMAs are compressed horizontally.")
rangeMaxFastSlopeBricks = input.float(0.60, "Range: Maximum Fast-MA Slope (Bricks)", minval=0.0, step=0.05, group=groupOptimization, tooltip="Increase to 0.60 to reject entries when trend momentum is flat.")
useADXFilter = input.bool(true, "Enable ADX Trend Strength Filter", group=groupOptimization)
adxThreshold = input.float(18.0, "Minimum ADX for Trading", minval=10.0, maxval=40.0, step=1.0, group=groupOptimization)

groupM2Select = "Model 1 / M2 EMA Target Selection"
emaPullbackTarget = input.string("Dynamic Momentum", "EMA Pullback Target", options=["Dynamic Momentum", "Fast MA Only", "Slow MA Only", "Cloud Zone (Any)"], group=groupM2Select, tooltip="Dynamic Momentum: uses Fast MA in strong trends and Slow MA in steady trends.")'''

text = text.replace(old_range_inputs, new_range_inputs)

# 2. Add ADX calculation to the script
old_slope = '''float fastMaSlopeInBricks = math.abs(emaFast - emaFast[rangeLookbackBricks]) / safeRenkoBrickSize
bool compressedRangeMarket = emaCloudWidthInBricks <= rangeMaxCloudWidthBricks and fastMaSlopeInBricks <= rangeMaxFastSlopeBricks
bool improvedMode = optimizationMode == "Improved"
bool marketAllowsEntry = not (improvedMode and useRangeFilter and compressedRangeMarket)'''

new_slope_and_adx = '''// ADX Calculation for Trend Strength
[dmiPlus, dmiMinus, adxValue] = ta.dmi(14, 14)
bool adxAllowsEntry = not (improvedMode and useADXFilter) or adxValue >= adxThreshold

float fastMaSlopeInBricks = math.abs(emaFast - emaFast[rangeLookbackBricks]) / safeRenkoBrickSize
bool compressedRangeMarket = emaCloudWidthInBricks <= rangeMaxCloudWidthBricks and fastMaSlopeInBricks <= rangeMaxFastSlopeBricks
bool improvedMode = optimizationMode == "Improved"
bool marketAllowsEntry = not (improvedMode and useRangeFilter and compressedRangeMarket) and adxAllowsEntry'''

text = text.replace(old_slope, new_slope_and_adx)

# 3. Model 1 (EMA Cloud pullback) Dynamic selector
old_touch = 'bool priceTouchedCloud = renkoLow <= emaCloudTop and renkoHigh >= emaCloudBottom'
new_touch = '''bool priceTouchedCloud = emaPullbackTarget == "Cloud Zone (Any)" ? (renkoLow <= emaCloudTop and renkoHigh >= emaCloudBottom) :
                         emaPullbackTarget == "Fast MA Only" ? (renkoLow <= emaFast and renkoHigh >= emaFast) :
                         emaPullbackTarget == "Slow MA Only" ? (renkoLow <= emaSlow and renkoHigh >= emaSlow) :
                         (fastMaSlopeInBricks > 0.4 ? (renkoLow <= emaFast and renkoHigh >= emaFast) : (renkoLow <= emaCloudTop and renkoHigh >= emaCloudBottom))'''
text = text.replace(old_touch, new_touch)

# 4. Optional Renko-Scale Trailing and Target Engine (defaults to false so original trend-riding is 100% preserved)
insert_trailing_inputs = '''useCloudProtectiveExit = input.bool(false, "Enable 2-Candle EMA Cloud Protective Exit", group=groupExitQuality)

groupOptionalExits = "Optional Renko Targets and Trailing"
enableRenkoTargetExit = input.bool(false, "Enable Fixed Renko Brick Target (TP)", group=groupOptionalExits, tooltip="If false, the strategy rides the full trend with Supertrend Plus.")
renkoTargetBricks = input.float(4.0, "Target Distance (Renko Bricks)", minval=1.0, step=0.5, group=groupOptionalExits)
enableRenkoTrailingSL = input.bool(false, "Enable Renko Trailing Stop", group=groupOptionalExits, tooltip="If false, exits occur on confirmed Supertrend Plus reversal/invalidation.")
renkoTrailDistanceBricks = input.float(3.0, "Trailing Distance (Renko Bricks)", minval=1.0, step=0.5, group=groupOptionalExits)'''

text = text.replace('useCloudProtectiveExit = input.bool(false, "Enable 2-Candle EMA Cloud Protective Exit", group=groupExitQuality)', insert_trailing_inputs)

# 5. Add execution variables and logic
old_exec_vars = '''varip int longEntryCount = 0
varip int shortEntryCount = 0
varip float activeOptionStrike = na
varip float activeCalculatedQty = na
varip string activeOptionSymbol = ""
varip string activeOptionType = ""'''

new_exec_vars = '''varip int longEntryCount = 0
varip int shortEntryCount = 0
varip float activeOptionStrike = na
varip float activeCalculatedQty = na
varip string activeOptionSymbol = ""
varip string activeOptionType = ""

var float posEntryPrice = na
var float posPeakPrice  = na
var float posTargetPrice = na
var float posTrailingSL  = na'''

text = text.replace(old_exec_vars, new_exec_vars)

# 6. Optional Target and Trailing Exit logic
old_reversal = '''if executionSlotAvailable and hasPosition and (reversalToLong or reversalToShort or stInvalidationEvent)
    strategy.close_all(comment="EXIT")
    longEntryCount := 0
    shortEntryCount := 0
    activeOptionStrike := na
    activeCalculatedQty := na
    activeOptionSymbol := ""
    activeOptionType := ""
    lastExecutionMinute := executionMinute'''

new_reversal_logic = '''// Optional Renko Target / Trailing Execution
if hasLongPosition
    posPeakPrice := math.max(nz(posPeakPrice, high), high)
    if enableRenkoTrailingSL and not na(posPeakPrice)
        posTrailingSL := posPeakPrice - (renkoTrailDistanceBricks * safeRenkoBrickSize)
    bool targetHit = enableRenkoTargetExit and not na(posTargetPrice) and high >= posTargetPrice
    bool trailHit  = enableRenkoTrailingSL and not na(posTrailingSL) and (close < posTrailingSL or low <= posTrailingSL)
    if targetHit or trailHit
        strategy.close_all(comment=targetHit ? "TARGET HIT" : "TRAIL SL HIT")
        longEntryCount := 0
        shortEntryCount := 0
        activeOptionStrike := na
        activeCalculatedQty := na
        activeOptionSymbol := ""
        activeOptionType := ""
        posEntryPrice := na
        posPeakPrice := na
        posTargetPrice := na
        posTrailingSL := na
        lastExecutionMinute := executionMinute

else if hasShortPosition
    posPeakPrice := math.min(nz(posPeakPrice, low), low)
    if enableRenkoTrailingSL and not na(posPeakPrice)
        posTrailingSL := posPeakPrice + (renkoTrailDistanceBricks * safeRenkoBrickSize)
    bool targetHit = enableRenkoTargetExit and not na(posTargetPrice) and low <= posTargetPrice
    bool trailHit  = enableRenkoTrailingSL and not na(posTrailingSL) and (close > posTrailingSL or high >= posTrailingSL)
    if targetHit or trailHit
        strategy.close_all(comment=targetHit ? "TARGET HIT" : "TRAIL SL HIT")
        longEntryCount := 0
        shortEntryCount := 0
        activeOptionStrike := na
        activeCalculatedQty := na
        activeOptionSymbol := ""
        activeOptionType := ""
        posEntryPrice := na
        posPeakPrice := na
        posTargetPrice := na
        posTrailingSL := na
        lastExecutionMinute := executionMinute

// Full Trend Reversal & Invalidation Exit (Primary Engine)
if executionSlotAvailable and hasPosition and (reversalToLong or reversalToShort or stInvalidationEvent)
    strategy.close_all(comment="TREND REVERSAL EXIT")
    longEntryCount := 0
    shortEntryCount := 0
    activeOptionStrike := na
    activeCalculatedQty := na
    activeOptionSymbol := ""
    activeOptionType := ""
    posEntryPrice := na
    posPeakPrice := na
    posTargetPrice := na
    posTrailingSL := na
    lastExecutionMinute := executionMinute'''

text = text.replace(old_reversal, new_reversal_logic)

# 7. Record entry prices for optional targets
old_long_entry = '''        strategy.entry(optionMode == "Buying" ? "BUY CE" : "SHORT PE", strategy.long, qty=optQty)
        longEntryCount := 1
        shortEntryCount := 0
        lastExecutionMinute := executionMinute
        lastEntryRenkoBrickCounter := confirmedRenkoBrickCounter'''

new_long_entry = '''        strategy.entry(optionMode == "Buying" ? "BUY CE" : "SHORT PE", strategy.long, qty=optQty)
        longEntryCount := 1
        shortEntryCount := 0
        lastExecutionMinute := executionMinute
        lastEntryRenkoBrickCounter := confirmedRenkoBrickCounter
        posEntryPrice := close
        posPeakPrice  := high
        posTargetPrice := close + (renkoTargetBricks * safeRenkoBrickSize)
        posTrailingSL  := close - (renkoTrailDistanceBricks * safeRenkoBrickSize)'''

text = text.replace(old_long_entry, new_long_entry)

old_short_entry = '''        strategy.entry(optionMode == "Buying" ? "BUY PE" : "SHORT CE", strategy.short, qty=optQty)
        shortEntryCount := 1
        longEntryCount := 0
        lastExecutionMinute := executionMinute
        lastEntryRenkoBrickCounter := confirmedRenkoBrickCounter'''

new_short_entry = '''        strategy.entry(optionMode == "Buying" ? "BUY PE" : "SHORT CE", strategy.short, qty=optQty)
        shortEntryCount := 1
        longEntryCount := 0
        lastExecutionMinute := executionMinute
        lastEntryRenkoBrickCounter := confirmedRenkoBrickCounter
        posEntryPrice := close
        posPeakPrice  := low
        posTargetPrice := close - (renkoTargetBricks * safeRenkoBrickSize)
        posTrailingSL  := close + (renkoTrailDistanceBricks * safeRenkoBrickSize)'''

text = text.replace(old_short_entry, new_short_entry)

with open(r'F:\Antigravity Folder\RENKO_Equal_Authority_EMA_Supertrend_3Model_Audited.pine', 'w', encoding='utf-8') as f:
    f.write(text)

print('Updated RENKO_Equal_Authority_EMA_Supertrend_3Model_Audited.pine cleanly!')
