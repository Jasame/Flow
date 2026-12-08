"""Write ios/Flow.xcodeproj/project.pbxproj and the two shared schemes (folder-synchronized groups, objectVersion 77)."""
import hashlib, sys
from pathlib import Path

# The project file is never edited by hand: change this script and run it (python3 ios/tools/gen_pbxproj.py).
ios = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent


def oid(name):
    return hashlib.md5(('flow-ios/' + name).encode()).hexdigest()[:24].upper()


I = {n: oid(n) for n in '''project main_group products_group config_group app_group unit_group ui_group
app_product unit_product ui_product shared_xc beta_xc release_xc
app_target unit_target ui_target app_sources app_frameworks app_resources unit_sources unit_frameworks unit_resources
ui_sources ui_frameworks ui_resources unit_proxy ui_proxy unit_dep ui_dep app_exceptions
proj_list app_list unit_list ui_list proj_beta proj_release app_beta app_release unit_beta unit_release ui_beta ui_release
shared_group shared_js shared_js_build
widget_group widget_product widget_target widget_sources widget_frameworks widget_resources widget_list widget_beta widget_release
widget_exceptions common_group embed_phase widget_embed_build widget_proxy widget_dep
share_group share_product share_target share_sources share_frameworks share_resources share_list share_beta share_release
share_exceptions share_embed_build share_proxy share_dep'''.split()}

CAM = '问题反馈时可以拍一张照片当截图。只在你选「拍照」时打开相机，照片只随这条反馈发出。'
MIC = '语流要用麦克风录下你说的英语（跟读、口语对话、发音练习）。只在你点录音的那几秒打开，录音只用来给你批改。'

app_settings = {
    'ASSETCATALOG_COMPILER_APPICON_NAME': '"$(FLOW_APP_ICON)"',
    'ASSETCATALOG_COMPILER_GLOBAL_ACCENT_COLOR_NAME': 'AccentColor',
    'CODE_SIGN_ENTITLEMENTS': 'Flow/Flow.entitlements',
    'GENERATE_INFOPLIST_FILE': 'YES',
    'INFOPLIST_FILE': 'Flow/Info.plist',
    'INFOPLIST_KEY_CFBundleDisplayName': '"$(FLOW_DISPLAY_NAME)"',
    'INFOPLIST_KEY_LSApplicationCategoryType': '"public.app-category.education"',
    'INFOPLIST_KEY_NSCameraUsageDescription': f'"{CAM}"',
    'INFOPLIST_KEY_NSMicrophoneUsageDescription': f'"{MIC}"',
    'INFOPLIST_KEY_NSSupportsLiveActivities': 'YES',
    'INFOPLIST_KEY_UIApplicationSupportsIndirectInputEvents': 'YES',
    'INFOPLIST_KEY_UISupportedInterfaceOrientations_iPad': '"UIInterfaceOrientationPortrait UIInterfaceOrientationPortraitUpsideDown UIInterfaceOrientationLandscapeLeft UIInterfaceOrientationLandscapeRight"',
    'INFOPLIST_KEY_UISupportedInterfaceOrientations_iPhone': '"UIInterfaceOrientationPortrait UIInterfaceOrientationLandscapeLeft UIInterfaceOrientationLandscapeRight"',
    'LD_RUNPATH_SEARCH_PATHS': '(\n\t\t\t\t\t"$(inherited)",\n\t\t\t\t\t"@executable_path/Frameworks",\n\t\t\t\t)',
    'PRODUCT_BUNDLE_IDENTIFIER': '"$(FLOW_BUNDLE_ID)"',
    'PRODUCT_NAME': 'Flow',
    'SWIFT_EMIT_LOC_STRINGS': 'YES',
}
# the widgets (home and lock screen, Control Center, the review's Live Activity): an app extension in the app
widget_settings = {
    'APPLICATION_EXTENSION_API_ONLY': 'YES',
    'CODE_SIGN_ENTITLEMENTS': 'FlowWidgets/FlowWidgets.entitlements',
    'GENERATE_INFOPLIST_FILE': 'YES',
    'INFOPLIST_FILE': 'FlowWidgets/Info.plist',
    'INFOPLIST_KEY_CFBundleDisplayName': '"$(FLOW_DISPLAY_NAME)"',
    'LD_RUNPATH_SEARCH_PATHS': '(\n\t\t\t\t\t"$(inherited)",\n\t\t\t\t\t"@executable_path/Frameworks",\n\t\t\t\t\t"@executable_path/../../Frameworks",\n\t\t\t\t)',
    'PRODUCT_BUNDLE_IDENTIFIER': '"$(FLOW_BUNDLE_ID).widgets"',
    'PRODUCT_NAME': '"$(TARGET_NAME)"',
    'SKIP_INSTALL': 'YES',
    'SWIFT_DEFAULT_ACTOR_ISOLATION': 'nonisolated',
    'SWIFT_EMIT_LOC_STRINGS': 'YES',
}
# the share sheet's 「用语流查词」: an app extension in the app (Release: its Info-Release.plist offers it to nothing)
share_settings = {
    **widget_settings,
    'CODE_SIGN_ENTITLEMENTS': 'FlowShare/FlowShare.entitlements',
    'INFOPLIST_FILE': 'FlowShare/Info.plist',
    'INFOPLIST_KEY_CFBundleDisplayName': '"用语流查词"',
    'PRODUCT_BUNDLE_IDENTIFIER': '"$(FLOW_BUNDLE_ID).share"',
    'SWIFT_DEFAULT_ACTOR_ISOLATION': 'MainActor',
}
share_release_settings = {**share_settings, 'INFOPLIST_FILE': 'FlowShare/Info-Release.plist'}
unit_settings = {
    'BUNDLE_LOADER': '"$(TEST_HOST)"',
    'GENERATE_INFOPLIST_FILE': 'YES',
    'PRODUCT_BUNDLE_IDENTIFIER': 'cn.flowlang.app.tests',
    'PRODUCT_NAME': '"$(TARGET_NAME)"',
    'SWIFT_DEFAULT_ACTOR_ISOLATION': 'nonisolated',
    'SWIFT_EMIT_LOC_STRINGS': 'NO',
    'TEST_HOST': '"$(BUILT_PRODUCTS_DIR)/Flow.app/$(BUNDLE_EXECUTABLE_FOLDER_PATH)/Flow"',
}
ui_settings = {
    'GENERATE_INFOPLIST_FILE': 'YES',
    'PRODUCT_BUNDLE_IDENTIFIER': 'cn.flowlang.app.uitests',
    'PRODUCT_NAME': '"$(TARGET_NAME)"',
    'SWIFT_DEFAULT_ACTOR_ISOLATION': 'nonisolated',
    'SWIFT_EMIT_LOC_STRINGS': 'NO',
    'TEST_TARGET_NAME': 'Flow',
}
proj_common = {
    'ALWAYS_SEARCH_USER_PATHS': 'NO',
    'CLANG_ENABLE_OBJC_ARC': 'YES',
    'CLANG_WARN_DOCUMENTATION_COMMENTS': 'YES',
    'COPY_PHASE_STRIP': 'NO',
    'ENABLE_STRICT_OBJC_MSGSEND': 'YES',
    'GCC_C_LANGUAGE_STANDARD': 'gnu17',
}


def settings(d, indent='\t\t\t\t'):
    return ''.join(f'{indent}{k} = {v};\n' for k, v in sorted(d.items()))


def config(key, name, base, d):
    return f'''\t\t{I[key]} /* {name} */ = {{
\t\t\tisa = XCBuildConfiguration;
\t\t\tbaseConfigurationReference = {I[base]} /* {name}.xcconfig */;
\t\t\tbuildSettings = {{
{settings(d)}\t\t\t}};
\t\t\tname = {name};
\t\t}};
'''


def target(key, name, product, product_file, ptype, sources, frameworks, resources, group, deps, lst, exceptions=False, groups=(), extra=()):
    dep = ''.join(f'\t\t\t\t{I[d]} /* PBXTargetDependency */,\n' for d in deps)
    more = ''.join(f'\t\t\t\t{I[g]} /* {label} */,\n' for g, label in groups)
    phases = ''.join(f'\t\t\t\t{I[k]} /* {label} */,\n' for k, label in extra)
    return f'''\t\t{I[key]} /* {name} */ = {{
\t\t\tisa = PBXNativeTarget;
\t\t\tbuildConfigurationList = {I[lst]} /* Build configuration list for PBXNativeTarget "{name}" */;
\t\t\tbuildPhases = (
\t\t\t\t{I[sources]} /* Sources */,
\t\t\t\t{I[frameworks]} /* Frameworks */,
\t\t\t\t{I[resources]} /* Resources */,
{phases}\t\t\t);
\t\t\tbuildRules = (
\t\t\t);
\t\t\tdependencies = (
{dep}\t\t\t);
\t\t\tfileSystemSynchronizedGroups = (
\t\t\t\t{I[group]} /* {name} */,
{more}\t\t\t);
\t\t\tname = {name};
\t\t\tpackageProductDependencies = (
\t\t\t);
\t\t\tproductName = {name};
\t\t\tproductReference = {I[product]} /* {product_file} */;
\t\t\tproductType = "{ptype}";
\t\t}};
'''


def phase(key, isa, name):
    return f'''\t\t{I[key]} /* {name} */ = {{
\t\t\tisa = {isa};
\t\t\tbuildActionMask = 2147483647;
\t\t\tfiles = (
\t\t\t);
\t\t\trunOnlyForDeploymentPostprocessing = 0;
\t\t}};
'''


def phase_with(key, isa, name, files):
    lines = ''.join(f'\t\t\t\t{I[k]} /* {label} */,\n' for k, label in files)
    return f'''\t\t{I[key]} /* {name} */ = {{
\t\t\tisa = {isa};
\t\t\tbuildActionMask = 2147483647;
\t\t\tfiles = (
{lines}\t\t\t);
\t\t\trunOnlyForDeploymentPostprocessing = 0;
\t\t}};
'''


def clist(key, owner, a, b):
    return f'''\t\t{I[key]} /* Build configuration list for {owner} */ = {{
\t\t\tisa = XCConfigurationList;
\t\t\tbuildConfigurations = (
\t\t\t\t{I[a]} /* Beta */,
\t\t\t\t{I[b]} /* Release */,
\t\t\t);
\t\t\tdefaultConfigurationIsVisible = 0;
\t\t\tdefaultConfigurationName = Beta;
\t\t}};
'''


pbx = f'''// !$*UTF8*$!
{{
\tarchiveVersion = 1;
\tclasses = {{
\t}};
\tobjectVersion = 77;
\tobjects = {{

/* Begin PBXBuildFile section */
\t\t{I['shared_js_build']} /* flowapp.js in Resources */ = {{isa = PBXBuildFile; fileRef = {I['shared_js']} /* flowapp.js */; }};
\t\t{I['widget_embed_build']} /* FlowWidgets.appex in Embed Foundation Extensions */ = {{isa = PBXBuildFile; fileRef = {I['widget_product']} /* FlowWidgets.appex */; settings = {{ATTRIBUTES = (RemoveHeadersOnCopy, ); }}; }};
\t\t{I['share_embed_build']} /* FlowShare.appex in Embed Foundation Extensions */ = {{isa = PBXBuildFile; fileRef = {I['share_product']} /* FlowShare.appex */; settings = {{ATTRIBUTES = (RemoveHeadersOnCopy, ); }}; }};
/* End PBXBuildFile section */

/* Begin PBXContainerItemProxy section */
\t\t{I['unit_proxy']} /* PBXContainerItemProxy */ = {{
\t\t\tisa = PBXContainerItemProxy;
\t\t\tcontainerPortal = {I['project']} /* Project object */;
\t\t\tproxyType = 1;
\t\t\tremoteGlobalIDString = {I['app_target']};
\t\t\tremoteInfo = Flow;
\t\t}};
\t\t{I['ui_proxy']} /* PBXContainerItemProxy */ = {{
\t\t\tisa = PBXContainerItemProxy;
\t\t\tcontainerPortal = {I['project']} /* Project object */;
\t\t\tproxyType = 1;
\t\t\tremoteGlobalIDString = {I['app_target']};
\t\t\tremoteInfo = Flow;
\t\t}};
\t\t{I['widget_proxy']} /* PBXContainerItemProxy */ = {{
\t\t\tisa = PBXContainerItemProxy;
\t\t\tcontainerPortal = {I['project']} /* Project object */;
\t\t\tproxyType = 1;
\t\t\tremoteGlobalIDString = {I['widget_target']};
\t\t\tremoteInfo = FlowWidgets;
\t\t}};
\t\t{I['share_proxy']} /* PBXContainerItemProxy */ = {{
\t\t\tisa = PBXContainerItemProxy;
\t\t\tcontainerPortal = {I['project']} /* Project object */;
\t\t\tproxyType = 1;
\t\t\tremoteGlobalIDString = {I['share_target']};
\t\t\tremoteInfo = FlowShare;
\t\t}};
/* End PBXContainerItemProxy section */

/* Begin PBXCopyFilesBuildPhase section */
\t\t{I['embed_phase']} /* Embed Foundation Extensions */ = {{
\t\t\tisa = PBXCopyFilesBuildPhase;
\t\t\tbuildActionMask = 2147483647;
\t\t\tdstPath = "";
\t\t\tdstSubfolderSpec = 13;
\t\t\tfiles = (
\t\t\t\t{I['widget_embed_build']} /* FlowWidgets.appex in Embed Foundation Extensions */,
\t\t\t\t{I['share_embed_build']} /* FlowShare.appex in Embed Foundation Extensions */,
\t\t\t);
\t\t\tname = "Embed Foundation Extensions";
\t\t\trunOnlyForDeploymentPostprocessing = 0;
\t\t}};
/* End PBXCopyFilesBuildPhase section */

/* Begin PBXFileReference section */
\t\t{I['app_product']} /* Flow.app */ = {{isa = PBXFileReference; explicitFileType = wrapper.application; includeInIndex = 0; path = Flow.app; sourceTree = BUILT_PRODUCTS_DIR; }};
\t\t{I['unit_product']} /* FlowTests.xctest */ = {{isa = PBXFileReference; explicitFileType = wrapper.cfbundle; includeInIndex = 0; path = FlowTests.xctest; sourceTree = BUILT_PRODUCTS_DIR; }};
\t\t{I['ui_product']} /* FlowUITests.xctest */ = {{isa = PBXFileReference; explicitFileType = wrapper.cfbundle; includeInIndex = 0; path = FlowUITests.xctest; sourceTree = BUILT_PRODUCTS_DIR; }};
\t\t{I['widget_product']} /* FlowWidgets.appex */ = {{isa = PBXFileReference; explicitFileType = "wrapper.app-extension"; includeInIndex = 0; path = FlowWidgets.appex; sourceTree = BUILT_PRODUCTS_DIR; }};
\t\t{I['share_product']} /* FlowShare.appex */ = {{isa = PBXFileReference; explicitFileType = "wrapper.app-extension"; includeInIndex = 0; path = FlowShare.appex; sourceTree = BUILT_PRODUCTS_DIR; }};
\t\t{I['shared_xc']} /* Shared.xcconfig */ = {{isa = PBXFileReference; lastKnownFileType = text.xcconfig; path = Shared.xcconfig; sourceTree = "<group>"; }};
\t\t{I['beta_xc']} /* Beta.xcconfig */ = {{isa = PBXFileReference; lastKnownFileType = text.xcconfig; path = Beta.xcconfig; sourceTree = "<group>"; }};
\t\t{I['release_xc']} /* Release.xcconfig */ = {{isa = PBXFileReference; lastKnownFileType = text.xcconfig; path = Release.xcconfig; sourceTree = "<group>"; }};
\t\t{I['shared_js']} /* flowapp.js */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.javascript; path = flowapp.js; sourceTree = "<group>"; }};
/* End PBXFileReference section */

/* Begin PBXFileSystemSynchronizedBuildFileExceptionSet section */
\t\t{I['app_exceptions']} /* Exceptions for "Flow" folder in "Flow" target */ = {{
\t\t\tisa = PBXFileSystemSynchronizedBuildFileExceptionSet;
\t\t\tmembershipExceptions = (
\t\t\t\tFlow.entitlements,
\t\t\t\tInfo.plist,
\t\t\t);
\t\t\ttarget = {I['app_target']} /* Flow */;
\t\t}};
\t\t{I['widget_exceptions']} /* Exceptions for "FlowWidgets" folder in "FlowWidgets" target */ = {{
\t\t\tisa = PBXFileSystemSynchronizedBuildFileExceptionSet;
\t\t\tmembershipExceptions = (
\t\t\t\tFlowWidgets.entitlements,
\t\t\t\tInfo.plist,
\t\t\t);
\t\t\ttarget = {I['widget_target']} /* FlowWidgets */;
\t\t}};
\t\t{I['share_exceptions']} /* Exceptions for "FlowShare" folder in "FlowShare" target */ = {{
\t\t\tisa = PBXFileSystemSynchronizedBuildFileExceptionSet;
\t\t\tmembershipExceptions = (
\t\t\t\tFlowShare.entitlements,
\t\t\t\t"Info-Release.plist",
\t\t\t\tInfo.plist,
\t\t\t);
\t\t\ttarget = {I['share_target']} /* FlowShare */;
\t\t}};
/* End PBXFileSystemSynchronizedBuildFileExceptionSet section */

/* Begin PBXFileSystemSynchronizedRootGroup section */
\t\t{I['app_group']} /* Flow */ = {{
\t\t\tisa = PBXFileSystemSynchronizedRootGroup;
\t\t\texceptions = (
\t\t\t\t{I['app_exceptions']} /* Exceptions for "Flow" folder in "Flow" target */,
\t\t\t);
\t\t\tpath = Flow;
\t\t\tsourceTree = "<group>";
\t\t}};
\t\t{I['common_group']} /* Common */ = {{
\t\t\tisa = PBXFileSystemSynchronizedRootGroup;
\t\t\tpath = Common;
\t\t\tsourceTree = "<group>";
\t\t}};
\t\t{I['widget_group']} /* FlowWidgets */ = {{
\t\t\tisa = PBXFileSystemSynchronizedRootGroup;
\t\t\texceptions = (
\t\t\t\t{I['widget_exceptions']} /* Exceptions for "FlowWidgets" folder in "FlowWidgets" target */,
\t\t\t);
\t\t\tpath = FlowWidgets;
\t\t\tsourceTree = "<group>";
\t\t}};
\t\t{I['share_group']} /* FlowShare */ = {{
\t\t\tisa = PBXFileSystemSynchronizedRootGroup;
\t\t\texceptions = (
\t\t\t\t{I['share_exceptions']} /* Exceptions for "FlowShare" folder in "FlowShare" target */,
\t\t\t);
\t\t\tpath = FlowShare;
\t\t\tsourceTree = "<group>";
\t\t}};
\t\t{I['unit_group']} /* FlowTests */ = {{
\t\t\tisa = PBXFileSystemSynchronizedRootGroup;
\t\t\tpath = FlowTests;
\t\t\tsourceTree = "<group>";
\t\t}};
\t\t{I['ui_group']} /* FlowUITests */ = {{
\t\t\tisa = PBXFileSystemSynchronizedRootGroup;
\t\t\tpath = FlowUITests;
\t\t\tsourceTree = "<group>";
\t\t}};
/* End PBXFileSystemSynchronizedRootGroup section */

/* Begin PBXFrameworksBuildPhase section */
{phase('app_frameworks', 'PBXFrameworksBuildPhase', 'Frameworks')}{phase('unit_frameworks', 'PBXFrameworksBuildPhase', 'Frameworks')}{phase('ui_frameworks', 'PBXFrameworksBuildPhase', 'Frameworks')}{phase('widget_frameworks', 'PBXFrameworksBuildPhase', 'Frameworks')}{phase('share_frameworks', 'PBXFrameworksBuildPhase', 'Frameworks')}/* End PBXFrameworksBuildPhase section */

/* Begin PBXGroup section */
\t\t{I['main_group']} = {{
\t\t\tisa = PBXGroup;
\t\t\tchildren = (
\t\t\t\t{I['config_group']} /* Config */,
\t\t\t\t{I['shared_group']} /* Shared */,
\t\t\t\t{I['app_group']} /* Flow */,
\t\t\t\t{I['common_group']} /* Common */,
\t\t\t\t{I['widget_group']} /* FlowWidgets */,
\t\t\t\t{I['share_group']} /* FlowShare */,
\t\t\t\t{I['unit_group']} /* FlowTests */,
\t\t\t\t{I['ui_group']} /* FlowUITests */,
\t\t\t\t{I['products_group']} /* Products */,
\t\t\t);
\t\t\tsourceTree = "<group>";
\t\t}};
\t\t{I['config_group']} /* Config */ = {{
\t\t\tisa = PBXGroup;
\t\t\tchildren = (
\t\t\t\t{I['shared_xc']} /* Shared.xcconfig */,
\t\t\t\t{I['beta_xc']} /* Beta.xcconfig */,
\t\t\t\t{I['release_xc']} /* Release.xcconfig */,
\t\t\t);
\t\t\tpath = Config;
\t\t\tsourceTree = "<group>";
\t\t}};
\t\t{I['shared_group']} /* Shared */ = {{
\t\t\tisa = PBXGroup;
\t\t\tchildren = (
\t\t\t\t{I['shared_js']} /* flowapp.js */,
\t\t\t);
\t\t\tname = Shared;
\t\t\tpath = ../native;
\t\t\tsourceTree = "<group>";
\t\t}};
\t\t{I['products_group']} /* Products */ = {{
\t\t\tisa = PBXGroup;
\t\t\tchildren = (
\t\t\t\t{I['app_product']} /* Flow.app */,
\t\t\t\t{I['unit_product']} /* FlowTests.xctest */,
\t\t\t\t{I['ui_product']} /* FlowUITests.xctest */,
\t\t\t\t{I['widget_product']} /* FlowWidgets.appex */,
\t\t\t\t{I['share_product']} /* FlowShare.appex */,
\t\t\t);
\t\t\tname = Products;
\t\t\tsourceTree = "<group>";
\t\t}};
/* End PBXGroup section */

/* Begin PBXNativeTarget section */
{target('app_target', 'Flow', 'app_product', 'Flow.app', 'com.apple.product-type.application', 'app_sources', 'app_frameworks', 'app_resources', 'app_group', ['widget_dep', 'share_dep'], 'app_list', groups=[('common_group', 'Common')], extra=[('embed_phase', 'Embed Foundation Extensions')])}{target('unit_target', 'FlowTests', 'unit_product', 'FlowTests.xctest', 'com.apple.product-type.bundle.unit-test', 'unit_sources', 'unit_frameworks', 'unit_resources', 'unit_group', ['unit_dep'], 'unit_list')}{target('ui_target', 'FlowUITests', 'ui_product', 'FlowUITests.xctest', 'com.apple.product-type.bundle.ui-testing', 'ui_sources', 'ui_frameworks', 'ui_resources', 'ui_group', ['ui_dep'], 'ui_list')}{target('widget_target', 'FlowWidgets', 'widget_product', 'FlowWidgets.appex', 'com.apple.product-type.app-extension', 'widget_sources', 'widget_frameworks', 'widget_resources', 'widget_group', [], 'widget_list', groups=[('common_group', 'Common')])}{target('share_target', 'FlowShare', 'share_product', 'FlowShare.appex', 'com.apple.product-type.app-extension', 'share_sources', 'share_frameworks', 'share_resources', 'share_group', [], 'share_list', groups=[('common_group', 'Common')])}/* End PBXNativeTarget section */

/* Begin PBXProject section */
\t\t{I['project']} /* Project object */ = {{
\t\t\tisa = PBXProject;
\t\t\tattributes = {{
\t\t\t\tBuildIndependentTargetsInParallel = 1;
\t\t\t\tLastSwiftUpdateCheck = 2720;
\t\t\t\tLastUpgradeCheck = 2720;
\t\t\t\tTargetAttributes = {{
\t\t\t\t\t{I['app_target']} = {{
\t\t\t\t\t\tCreatedOnToolsVersion = 27.2;
\t\t\t\t\t}};
\t\t\t\t\t{I['unit_target']} = {{
\t\t\t\t\t\tCreatedOnToolsVersion = 27.2;
\t\t\t\t\t\tTestTargetID = {I['app_target']};
\t\t\t\t\t}};
\t\t\t\t\t{I['ui_target']} = {{
\t\t\t\t\t\tCreatedOnToolsVersion = 27.2;
\t\t\t\t\t\tTestTargetID = {I['app_target']};
\t\t\t\t\t}};
\t\t\t\t\t{I['widget_target']} = {{
\t\t\t\t\t\tCreatedOnToolsVersion = 27.2;
\t\t\t\t\t}};
\t\t\t\t\t{I['share_target']} = {{
\t\t\t\t\t\tCreatedOnToolsVersion = 27.2;
\t\t\t\t\t}};
\t\t\t\t}};
\t\t\t}};
\t\t\tbuildConfigurationList = {I['proj_list']} /* Build configuration list for PBXProject "Flow" */;
\t\t\tdevelopmentRegion = "zh-Hans";
\t\t\thasScannedForEncodings = 0;
\t\t\tknownRegions = (
\t\t\t\t"zh-Hans",
\t\t\t\tBase,
\t\t\t);
\t\t\tmainGroup = {I['main_group']};
\t\t\tminimizedProjectReferenceProxies = 1;
\t\t\tpreferredProjectObjectVersion = 77;
\t\t\tproductRefGroup = {I['products_group']} /* Products */;
\t\t\tprojectDirPath = "";
\t\t\tprojectRoot = "";
\t\t\ttargets = (
\t\t\t\t{I['app_target']} /* Flow */,
\t\t\t\t{I['unit_target']} /* FlowTests */,
\t\t\t\t{I['ui_target']} /* FlowUITests */,
\t\t\t\t{I['widget_target']} /* FlowWidgets */,
\t\t\t\t{I['share_target']} /* FlowShare */,
\t\t\t);
\t\t}};
/* End PBXProject section */

/* Begin PBXResourcesBuildPhase section */
{phase_with('app_resources', 'PBXResourcesBuildPhase', 'Resources', [('shared_js_build', 'flowapp.js in Resources')])}{phase('unit_resources', 'PBXResourcesBuildPhase', 'Resources')}{phase('ui_resources', 'PBXResourcesBuildPhase', 'Resources')}{phase('widget_resources', 'PBXResourcesBuildPhase', 'Resources')}{phase('share_resources', 'PBXResourcesBuildPhase', 'Resources')}/* End PBXResourcesBuildPhase section */

/* Begin PBXSourcesBuildPhase section */
{phase('app_sources', 'PBXSourcesBuildPhase', 'Sources')}{phase('unit_sources', 'PBXSourcesBuildPhase', 'Sources')}{phase('ui_sources', 'PBXSourcesBuildPhase', 'Sources')}{phase('widget_sources', 'PBXSourcesBuildPhase', 'Sources')}{phase('share_sources', 'PBXSourcesBuildPhase', 'Sources')}/* End PBXSourcesBuildPhase section */

/* Begin PBXTargetDependency section */
\t\t{I['unit_dep']} /* PBXTargetDependency */ = {{
\t\t\tisa = PBXTargetDependency;
\t\t\ttarget = {I['app_target']} /* Flow */;
\t\t\ttargetProxy = {I['unit_proxy']} /* PBXContainerItemProxy */;
\t\t}};
\t\t{I['ui_dep']} /* PBXTargetDependency */ = {{
\t\t\tisa = PBXTargetDependency;
\t\t\ttarget = {I['app_target']} /* Flow */;
\t\t\ttargetProxy = {I['ui_proxy']} /* PBXContainerItemProxy */;
\t\t}};
\t\t{I['widget_dep']} /* PBXTargetDependency */ = {{
\t\t\tisa = PBXTargetDependency;
\t\t\ttarget = {I['widget_target']} /* FlowWidgets */;
\t\t\ttargetProxy = {I['widget_proxy']} /* PBXContainerItemProxy */;
\t\t}};
\t\t{I['share_dep']} /* PBXTargetDependency */ = {{
\t\t\tisa = PBXTargetDependency;
\t\t\ttarget = {I['share_target']} /* FlowShare */;
\t\t\ttargetProxy = {I['share_proxy']} /* PBXContainerItemProxy */;
\t\t}};
/* End PBXTargetDependency section */

/* Begin XCBuildConfiguration section */
{config('proj_beta', 'Beta', 'beta_xc', proj_common)}{config('proj_release', 'Release', 'release_xc', proj_common)}{config('app_beta', 'Beta', 'beta_xc', app_settings)}{config('app_release', 'Release', 'release_xc', app_settings)}{config('unit_beta', 'Beta', 'beta_xc', unit_settings)}{config('unit_release', 'Release', 'release_xc', unit_settings)}{config('ui_beta', 'Beta', 'beta_xc', ui_settings)}{config('ui_release', 'Release', 'release_xc', ui_settings)}{config('widget_beta', 'Beta', 'beta_xc', widget_settings)}{config('widget_release', 'Release', 'release_xc', widget_settings)}{config('share_beta', 'Beta', 'beta_xc', share_settings)}{config('share_release', 'Release', 'release_xc', share_release_settings)}/* End XCBuildConfiguration section */

/* Begin XCConfigurationList section */
{clist('proj_list', 'PBXProject "Flow"', 'proj_beta', 'proj_release')}{clist('app_list', 'PBXNativeTarget "Flow"', 'app_beta', 'app_release')}{clist('unit_list', 'PBXNativeTarget "FlowTests"', 'unit_beta', 'unit_release')}{clist('ui_list', 'PBXNativeTarget "FlowUITests"', 'ui_beta', 'ui_release')}{clist('widget_list', 'PBXNativeTarget "FlowWidgets"', 'widget_beta', 'widget_release')}{clist('share_list', 'PBXNativeTarget "FlowShare"', 'share_beta', 'share_release')}/* End XCConfigurationList section */
\t}};
\trootObject = {I['project']} /* Project object */;
}}
'''
(ios / 'Flow.xcodeproj' / 'project.pbxproj').write_text(pbx)


def ref(key, name, product):
    return f'''<BuildableReference
               BuildableIdentifier = "primary"
               BlueprintIdentifier = "{I[key]}"
               BuildableName = "{product}"
               BlueprintName = "{name}"
               ReferencedContainer = "container:Flow.xcodeproj">
            </BuildableReference>'''


def scheme(run_cfg, archive_cfg, env_note):
    app = ref('app_target', 'Flow', 'Flow.app')
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<!-- {env_note} -->
<Scheme
   LastUpgradeVersion = "2720"
   version = "1.7">
   <BuildAction
      parallelizeBuildables = "YES"
      buildImplicitDependencies = "YES">
      <BuildActionEntries>
         <BuildActionEntry
            buildForTesting = "YES"
            buildForRunning = "YES"
            buildForProfiling = "YES"
            buildForArchiving = "YES"
            buildForAnalyzing = "YES">
            {app}
         </BuildActionEntry>
      </BuildActionEntries>
   </BuildAction>
   <TestAction
      buildConfiguration = "Beta"
      selectedDebuggerIdentifier = "Xcode.DebuggerFoundation.Debugger.LLDB"
      selectedLauncherIdentifier = "Xcode.DebuggerFoundation.Launcher.LLDB"
      shouldUseLaunchSchemeArgsEnv = "YES">
      <Testables>
         <TestableReference
            skipped = "NO"
            parallelizable = "NO">
            {ref('unit_target', 'FlowTests', 'FlowTests.xctest')}
         </TestableReference>
         <TestableReference
            skipped = "NO"
            parallelizable = "NO">
            {ref('ui_target', 'FlowUITests', 'FlowUITests.xctest')}
         </TestableReference>
      </Testables>
   </TestAction>
   <LaunchAction
      buildConfiguration = "{run_cfg}"
      selectedDebuggerIdentifier = "Xcode.DebuggerFoundation.Debugger.LLDB"
      selectedLauncherIdentifier = "Xcode.DebuggerFoundation.Launcher.LLDB"
      launchStyle = "0"
      useCustomWorkingDirectory = "NO"
      ignoresPersistentStateOnLaunch = "NO"
      debugDocumentVersioning = "YES"
      debugServiceExtension = "internal"
      allowLocationSimulation = "NO">
      <BuildableProductRunnable
         runnableDebuggingMode = "0">
         {app}
      </BuildableProductRunnable>
   </LaunchAction>
   <ProfileAction
      buildConfiguration = "Release"
      shouldUseLaunchSchemeArgsEnv = "YES"
      savedToolIdentifier = ""
      useCustomWorkingDirectory = "NO"
      debugDocumentVersioning = "YES">
      <BuildableProductRunnable
         runnableDebuggingMode = "0">
         {app}
      </BuildableProductRunnable>
   </ProfileAction>
   <AnalyzeAction
      buildConfiguration = "Beta">
   </AnalyzeAction>
   <ArchiveAction
      buildConfiguration = "{archive_cfg}"
      revealArchiveInOrganizer = "YES">
   </ArchiveAction>
</Scheme>
'''


sd = ios / 'Flow.xcodeproj' / 'xcshareddata' / 'xcschemes'
(sd / 'Flow-Beta.xcscheme').write_text(scheme('Beta', 'Beta', '语流内测: opens flow.jasa.hk (run, test, archive for a TestFlight build of the 内测版)'))
(sd / 'Flow-Release.xcscheme').write_text(scheme('Release', 'Release', '语流: opens flowlang.cn (run, archive for TestFlight / the App Store)'))
print('ok')
